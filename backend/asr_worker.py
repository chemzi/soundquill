"""Separate killable GPU worker wrapping existing FunASR; no model downloads."""
import os
import sys
import time

def start_stack_diagnostics(output):
    import faulthandler
    stream = open(os.path.join(os.path.dirname(output), 'asr-stacks.txt'), 'a', encoding='utf-8')
    try:
        faulthandler.enable(file=stream, all_threads=True)
        faulthandler.dump_traceback_later(20, repeat=True, file=stream, exit=False)
    except Exception:
        stream.close()
        raise
    return stream

def stop_stack_diagnostics(stream):
    if stream is not None:
        import faulthandler
        faulthandler.cancel_dump_traceback_later()
        faulthandler.disable()
        stream.flush(); os.fsync(stream.fileno()); stream.close()

_trace_stream = None

# Write before argparse, hashing, config validation or any heavy import.  The
# parent supplies --output; record only time/PID, never argv or config content.
if __name__ == '__main__':
    try:
        _output = sys.argv[sys.argv.index('--output') + 1]
        _root = sys.argv[sys.argv.index('--job-root') + 1] if '--job-root' in sys.argv else os.path.dirname(_output)
        _attempt = sys.argv[sys.argv.index('--attempt-id') + 1] if '--attempt-id' in sys.argv else ''
        if any(c not in '0123456789abcdef' for c in _attempt):
            _attempt = ''
        with open(os.path.join(_root, 'asr_entry.json'), 'w', encoding='utf-8') as _entry:
            _entry.write('{"stage":"python_entry","pid":%d,"timestamp_unix_ms":%d,"attempt_id":"%s"}' % (os.getpid(), int(time.time()*1000), _attempt))
            _entry.flush()
            os.fsync(_entry.fileno())
    except (ValueError, IndexError, OSError):
        pass
    if os.environ.get('SOUNDQUILL_ASR_TRACE_STACK') == '1':
        try:
            _trace_stream = start_stack_diagnostics(sys.argv[sys.argv.index('--output') + 1])
        except (ValueError, IndexError, OSError):
            pass
import argparse
import hashlib
import json
import socket
import uuid
import wave
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
try:
    from .asr_checkpoint import ChunkStore, atomic_json, encode, file_sha, model_identity, read_json, require_active
except ImportError:
    from asr_checkpoint import ChunkStore, atomic_json, encode, file_sha, model_identity, read_json, require_active

def blocked(*args, **kwargs):
    raise RuntimeError('SoundQuill offline worker: network/install disabled')

REVIEWED_ALIGNMENT = {
    'model.py':'d7e4d29783118829577c5640aa6340fb1355976d77745dfb67a819d78f8330c2',
    'tools/utils.py':'9fcad8d56d46d51918ab92240cff890ae09de1bf4b93811580378cb7ffb05320',
    'ctc.py':'76b7ced0ac00596890210728968f933ef05c5aac5d2ca36c79dd953ca0ff943d',
}

def check_alignment_source(config):
    for relative,expected in REVIEWED_ALIGNMENT.items():
        if hashlib.sha256((Path(config['nano_code'])/relative).read_bytes()).hexdigest()!=expected:
            raise RuntimeError('本地Nano对齐源码已变化，请复核时间单位与来源后再转写；不沿用旧声明。')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--audio', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--provider', choices=['nano', 'sensevoice'], default='nano')
    parser.add_argument('--job-root')
    parser.add_argument('--attempt-id')
    parser.add_argument('--input-receipt')
    parser.add_argument('--fingerprint-only',action='store_true')
    parser.add_argument('--input-boundary-policy',choices=['fixed20','pause-safe-v1'],default='fixed20')
    args = parser.parse_args()
    job_root=Path(args.job_root or Path(args.output).parent)
    job_root.mkdir(parents=True,exist_ok=True)
    attempt_id=args.attempt_id or uuid.uuid4().hex
    if args.attempt_id is None:
        atomic_json(job_root/'asr_attempt.json',{'attempt_id':attempt_id})
    require_active(job_root,attempt_id)
    def stage(name,**fields):
        require_active(job_root,attempt_id)
        value={'stage':name,'pid':os.getpid(),'timestamp_unix_ms':int(time.time()*1000),'attempt_id':attempt_id,**fields}
        atomic_json(job_root/'asr_stage.json',value)
        with (job_root/'asr-stage-events.jsonl').open('a',encoding='utf-8') as target:
            target.write(json.dumps(value)+'\n');target.flush();os.fsync(target.fileno())
    stage('worker_entry')
    config = json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
    if args.provider == 'nano':
        check_alignment_source(config)
    output = Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    stage('fingerprinting')
    with wave.open(args.audio,'rb') as source:
        rate,frames,channels=source.getframerate(),source.getnframes(),source.getnchannels()
    if channels!=1 or rate!=16000 or frames<=0:
        raise ValueError('转写音轨必须是有效16kHz单声道PCM，不沿用其他音轨的检查点。')
    chunk_frames=rate*20
    pause_boundary=None
    if args.input_boundary_policy!='fixed20':
        if args.provider!='nano':raise ValueError('停顿边界候选仅针对Nano，不自动换模型。')
        if __package__:
            from . import asr_pause_boundary as pause_boundary
        else:
            import asr_pause_boundary as pause_boundary
        windows=pause_boundary.plan_wav(args.audio,lambda:require_active(job_root,attempt_id))
    else:
        windows=[{'begin_frame':begin,'end_frame':min(begin+chunk_frames,frames)} for begin in range(0,frames,chunk_frames)]
    total=len(windows)
    def package_version(name):
        try:return version(name)
        except PackageNotFoundError:return 'unavailable'
    model_path=Path(config[f'{args.provider}_model'])
    descriptor={'audio_sha256':file_sha(args.audio),'frames':frames,'sample_rate':rate,'channels':channels,
                'chunk_frames':chunk_frames,'provider':args.provider,'model_path':str(model_path.resolve()),
                'model_config_sha256':file_sha(model_path/'config.yaml'),
                'model_content_sha256':model_identity(model_path),
                'model_revision':config.get(f'{args.provider}_revision','local-cache-revision-unverified'),
                'worker_sha256':file_sha(__file__),'torch_version':package_version('torch'),'funasr_version':package_version('funasr')}
    if args.provider=='nano':
        descriptor['alignment_code_sha256']={name:file_sha(Path(config['nano_code'])/name) for name in REVIEWED_ALIGNMENT}
    if pause_boundary:
        descriptor['input_boundary']={'settings':pause_boundary.SETTINGS,'plan':windows,'code_sha256':file_sha(pause_boundary.__file__)}
    receipt=read_json(args.input_receipt) if args.input_receipt else None
    if receipt:
        if receipt.get('audio_sha256')!=descriptor['audio_sha256'] or receipt.get('frames')!=frames:
            raise ValueError('输入准备凭据与实际音轨不一致，未复用检查点。')
        bound={key:receipt.get(key) for key in ('source_sha256','strategy','audio_sha256','frames')}
        if not isinstance(receipt.get('strategy'),dict) or receipt.get('prepared_identity')!=hashlib.sha256(encode(bound)).hexdigest():
            raise ValueError('输入准备凭据的策略/帧身份不完整，未复用检查点。')
        descriptor['input_preparation']={key:receipt.get(key) for key in ('source_sha256','strategy','prepared_identity')}
    else:descriptor['input_preparation']={'mode':'legacy-unbound-v1'}
    previous=read_json(job_root/'asr_checkpoint_current.json')
    store=ChunkStore(job_root,descriptor)
    chunks=[store.load(i,w['begin_frame'],w['end_frame']-w['begin_frame'],rate) for i,w in enumerate(windows)]
    resumed=sum(chunk is not None for chunk in chunks)
    def progress():
        completed=sum(chunk is not None for chunk in chunks)
        atomic_json(job_root/'asr_progress.json',{'attempt_id':attempt_id,'completed_chunks':completed,
                    'total_chunks':total,'resumed_chunks':resumed,'checkpoint_signature':store.signature,
                    'checkpoint_configuration_changed':bool(previous and previous.get('signature')!=store.signature)})
    progress()
    def publish(engine):
        value={'chunks':chunks,'engine':engine,'attempt_id':attempt_id,'resumed_chunks':resumed}
        if pause_boundary:value.update(input_plan=windows,input_boundary=pause_boundary.SETTINGS)
        atomic_json(output,value)
    if args.fingerprint_only:
        stage('fingerprint_ready')
        return
    saved_engine=store.engine()
    if resumed==total and saved_engine:
        stage('serializing')
        require_active(job_root,attempt_id)
        publish(saved_engine)
        stage('completed')
        return
    cache = output.parent / 'cache'
    for key in ('HF_HOME','HUGGINGFACE_HUB_CACHE','MODELSCOPE_CACHE','TORCH_HOME','NUMBA_CACHE_DIR','MPLCONFIGDIR','XDG_CACHE_HOME'):
        os.environ[key] = str(cache / key.lower())
    for key in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY','PYTHONDONTWRITEBYTECODE','PIP_NO_INDEX'):
        os.environ[key] = '1'
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.create_connection = blocked
    stage('imports')
    import torch
    import soundfile as sf
    from funasr import AutoModel
    import funasr.utils.install_model_requirements as installer
    installer.install_requirements = blocked
    stage('imports_complete')
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA不可用；本版要求已验证的GPU环境，不自动切换到CPU。')
    free, _ = torch.cuda.mem_get_info()
    if free < (3500 if args.provider == 'nano' else 1600) * 1048576:
        raise RuntimeError('可用显存不足，请释放其他GPU应用后重试。')
    stage('cuda_ready')
    model_path = Path(config[f'{args.provider}_model'])
    if not model_path.is_dir():
        raise RuntimeError('本地模型目录不存在，离线模式不会下载模型。')
    options = dict(model=str(model_path), device='cuda:0', trust_remote_code=False, disable_update=True,
                   disable_pbar=True, ncpu=4, log_level='ERROR')
    if args.provider == 'nano':
        sys.path.insert(0, config['nano_code'])
        import model  # Existing reviewed local implementation, not remote hub code.
        qwen = str(model_path / 'Qwen3-0.6B')
        options['llm_conf'] = {'init_param_path': qwen, 'load_kwargs': {'local_files_only': True}}
        options['tokenizer_conf'] = {'init_param_path': qwen}
    started = time.perf_counter()
    torch.cuda.reset_peak_memory_stats()
    stage('model_loading')
    engine = AutoModel(**options)
    stage('model_loaded')
    if not str(engine.kwargs.get('device')).startswith('cuda'):
        raise RuntimeError('ASR没有使用预期CUDA设备。')
    torch.cuda.synchronize()
    load_s = time.perf_counter() - started
    infer_started = time.perf_counter()
    with sf.SoundFile(args.audio) as source:
        for number,window in enumerate(windows):
            if chunks[number] is not None:
                continue
            require_active(job_root,attempt_id)
            begin=window['begin_frame'];count=window['end_frame']-begin
            source.seek(begin);audio=source.read(count,dtype='float32')
            chunk_path=output.parent/'asr_chunk.wav'
            sf.write(str(chunk_path),audio,rate,subtype='PCM_16')
            with torch.inference_mode():
                stage('chunk_inference',chunk_index=number,total_chunks=total)
                result=engine.generate(input=[str(chunk_path)],cache={},language='中文' if args.provider=='nano' else 'zh',
                                       itn=True,use_itn=True,batch_size=1,disable_pbar=True)
            torch.cuda.synchronize()
            require_active(job_root,attempt_id)
            chunks[number]=store.save(number,begin,count,rate,result)
            progress();stage('chunk_completed',chunk_index=number,total_chunks=total)
    revision = config.get(f'{args.provider}_revision', 'local-cache-revision-unverified')
    metadata = {'provider': args.provider, 'model': 'FunAudioLLM/Fun-ASR-Nano-2512' if args.provider=='nano' else 'SenseVoiceSmall', 'revision': revision,
                'funasr_version': __import__('funasr').__version__, 'torch_version': torch.__version__,
                'config_sha256': hashlib.sha256((model_path/'config.yaml').read_bytes()).hexdigest(),
                'worker_code_sha256': hashlib.sha256(Path(config['nano_code'],'model.py').read_bytes()).hexdigest() if args.provider=='nano' else None,
                'alignment': {'source':'existing-local-nano-ctc-decoder', 'method':'torchaudio.functional.forced_align',
                              'target':'final text CTC tokens', 'frame_stride_s':0.06, 'vad':False,
                              'utils_sha256':hashlib.sha256(Path(config['nano_code'],'tools','utils.py').read_bytes()).hexdigest(),
                              'ctc_sha256':hashlib.sha256(Path(config['nano_code'],'ctc.py').read_bytes()).hexdigest()} if args.provider=='nano' else None,
                'timing': {'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'} if args.provider=='nano' else None,
                'load_s': load_s, 'inference_s': time.perf_counter()-infer_started,
                'torch_peak_allocated_mib': torch.cuda.max_memory_allocated()/1048576,
                'torch_peak_reserved_mib': torch.cuda.max_memory_reserved()/1048576}
    if pause_boundary:
        metadata['input_boundary']={**pause_boundary.SETTINGS,'windows':len(windows),
            'unsafe_boundaries':sum(w['unsafe_boundary'] for w in windows),'inferred_frames':sum(w['end_frame']-w['begin_frame'] for w in windows)}
    store.engine(metadata)
    stage('serializing')
    require_active(job_root,attempt_id)
    publish(metadata)
    stage('completed')

if __name__ == '__main__':
    try:
        main()
    finally:
        stop_stack_diagnostics(_trace_stream)
