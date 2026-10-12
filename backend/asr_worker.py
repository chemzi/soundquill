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
        with open(os.path.join(os.path.dirname(_output), 'asr_entry.json'), 'w', encoding='utf-8') as _entry:
            _entry.write('{"stage":"python_entry","pid":%d,"timestamp_unix_ms":%d}' % (os.getpid(), int(time.time()*1000)))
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
from pathlib import Path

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
    args = parser.parse_args()
    stage_file=Path(args.output).parent/'asr_stage.json'
    def stage(name):
        with stage_file.open('w',encoding='utf-8') as target:
            target.write(json.dumps({'stage':name,'pid':os.getpid(),'timestamp_unix_ms':int(time.time()*1000)}))
            target.flush();os.fsync(target.fileno())
    stage('worker_entry')
    config = json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
    if args.provider == 'nano':
        check_alignment_source(config)
    output = Path(args.output)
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
    audio, rate = sf.read(args.audio, dtype='float32')
    total = (len(audio) + rate * 20 - 1) // (rate * 20)
    chunks = []
    infer_started = time.perf_counter()
    for number, begin in enumerate(range(0, len(audio), rate * 20)):
        chunk_path = output.parent / 'asr_chunk.wav'
        sf.write(str(chunk_path), audio[begin:begin+rate*20], rate, subtype='PCM_16')
        with torch.inference_mode():
            stage('chunk_inference')
            result = engine.generate(input=[str(chunk_path)], cache={}, language='中文' if args.provider == 'nano' else 'zh',
                                     itn=True, use_itn=True, batch_size=1, disable_pbar=True)
        torch.cuda.synchronize()
        chunks.append({'offset': begin/rate, 'duration':len(audio[begin:begin+rate*20])/rate, 'output': result})
        progress = {'completed_chunks': number+1, 'total_chunks': total}
        (output.parent / 'asr_progress.json').write_text(json.dumps(progress), encoding='utf-8')
        stage('chunk_completed')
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
    stage('serializing')
    with output.open('w', encoding='utf-8') as target:
        target.write(json.dumps({'chunks':chunks,'engine':metadata}, ensure_ascii=False, default=str))
        target.flush(); os.fsync(target.fileno())
    stage('completed')

if __name__ == '__main__':
    try:
        main()
    finally:
        stop_stack_diagnostics(_trace_stream)
