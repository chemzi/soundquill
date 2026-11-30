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
if __name__ == '__main__' and '--chunk-indices' not in sys.argv:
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
import random
import re
import socket
import subprocess
import traceback
import uuid
import wave
from dataclasses import dataclass
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
try:
    from .asr_checkpoint import ChunkStore, ProgressWatchdog, atomic_json, encode, file_sha, model_identity, read_json, require_active
    from .windows_asr_job import SuspendedASRProcess
except ImportError:
    from asr_checkpoint import ChunkStore, ProgressWatchdog, atomic_json, encode, file_sha, model_identity, read_json, require_active
    from windows_asr_job import SuspendedASRProcess

def blocked(*args, **kwargs):
    raise RuntimeError('SoundQuill offline worker: network/install disabled')

REVIEWED_ALIGNMENT = {
    'model.py':'d7e4d29783118829577c5640aa6340fb1355976d77745dfb67a819d78f8330c2',
    'tools/utils.py':'9fcad8d56d46d51918ab92240cff890ae09de1bf4b93811580378cb7ffb05320',
    'ctc.py':'76b7ced0ac00596890210728968f933ef05c5aac5d2ca36c79dd953ca0ff943d',
}

MIB = 1024 * 1024
SENSEVOICE_FRAME_MS = 60
NANO_MIN_FREE_MIB = 2200
NANO_SECONDARY_FREE_MIB = 2800
NANO_PRIMARY_PEAK_BUDGET_MIB = 2600

def check_alignment_source(config):
    for relative,expected in REVIEWED_ALIGNMENT.items():
        if hashlib.sha256((Path(config['nano_code'])/relative).read_bytes()).hexdigest()!=expected:
            raise RuntimeError('本地Nano对齐源码已变化，请复核时间单位与来源后再转写；不沿用旧声明。')

def task_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--audio', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--provider', choices=['nano', 'sensevoice'], default='nano')
    parser.add_argument('--job-root')
    parser.add_argument('--attempt-id')
    parser.add_argument('--input-receipt')
    parser.add_argument('--chunk-indices', type=Path)
    parser.add_argument('--fingerprint-only',action='store_true')
    parser.add_argument('--input-boundary-policy',choices=['fixed20','pause-safe-v1'],default='fixed20')
    return parser


@dataclass
class LoadedModel:
    identity: tuple
    engine: object
    torch: object
    soundfile: object
    initial_rng: tuple | None = None
    llm_dtype: str | None = None

    def reset_rng(self):
        import numpy
        python, array, cpu, gpu = self.initial_rng
        random.setstate(python)
        numpy.random.set_state(array)
        self.torch.random.set_rng_state(cpu)
        self.torch.cuda.set_rng_state(gpu, 0)


def configure_offline(cache):
    for key in ('HF_HOME','HUGGINGFACE_HUB_CACHE','MODELSCOPE_CACHE','TORCH_HOME','NUMBA_CACHE_DIR','MPLCONFIGDIR','XDG_CACHE_HOME'):
        os.environ[key] = str(cache / key.lower())
    for key in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY','PYTHONDONTWRITEBYTECODE','PIP_NO_INDEX'):
        os.environ[key] = '1'
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.create_connection = blocked


def physical_free_mib(torch):
    # On WDDM, cudaMemGetInfo can include memory outside the dedicated VRAM budget.
    try:
        uuid = str(torch.cuda.get_device_properties(0).uuid)
        gpu = uuid if uuid.startswith('GPU-') else f'GPU-{uuid}'
        free = subprocess.check_output(['nvidia-smi', '-i', gpu, '--query-gpu=memory.free',
                                       '--format=csv,noheader,nounits'], timeout=5,
                                      creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.DEVNULL)
        return int(free)
    except (AttributeError, OSError, subprocess.SubprocessError, ValueError):
        return None


def primary_growth_mib(torch):
    return max(0, NANO_PRIMARY_PEAK_BUDGET_MIB - torch.cuda.memory_reserved() / MIB)


def secondary_memory(torch):
    cuda_free = torch.cuda.mem_get_info()[0] / MIB
    physical_free = physical_free_mib(torch)
    primary_growth = primary_growth_mib(torch)
    available = max(0, min(cuda_free, physical_free) - primary_growth) if physical_free is not None else None
    return dict(cuda_free_before_secondary_mib=cuda_free, physical_free_before_secondary_mib=physical_free,
                primary_growth_allowance_mib=primary_growth, secondary_available_mib=available)


def load_model(config, provider, model_path, identity, stage, *, primary_headroom=None):
    stage('imports')
    import torch
    import soundfile
    from funasr import AutoModel
    import funasr.utils.install_model_requirements as installer
    installer.install_requirements = blocked
    stage('imports_complete')
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA不可用；本版要求已验证的GPU环境，不自动切换到CPU。')
    cuda_free = torch.cuda.mem_get_info()[0] / MIB
    physical_free = physical_free_mib(torch) if provider == 'nano' and os.name == 'nt' else None
    usable_free = min(cuda_free, physical_free) if physical_free is not None else cuda_free
    if usable_free < (NANO_MIN_FREE_MIB if provider == 'nano' else 1600):
        raise RuntimeError('可用显存不足，请释放其他GPU应用后重试。')
    if primary_headroom is not None:
        if physical_free is None or usable_free - primary_headroom() < NANO_SECONDARY_FREE_MIB:
            raise RuntimeError('第二路工作器可用显存下降，主工作器将继续转写。')
    stage('cuda_ready')
    options = dict(model=str(model_path), device='cuda:0', trust_remote_code=False, disable_update=True,
                   disable_pbar=True, ncpu=4, log_level='ERROR')
    llm_dtype = None
    if provider == 'nano':
        sys.path.insert(0, config['nano_code'])
        import model  # Existing reviewed local implementation, not remote hub code.
        qwen = str(model_path / 'Qwen3-0.6B')
        llm_dtype = 'bf16' if torch.cuda.is_bf16_supported() else 'fp16'
        options['llm_conf'] = {'init_param_path': qwen, 'llm_dtype': llm_dtype,
                               'load_kwargs': {'local_files_only': True}}
        options['tokenizer_conf'] = {'init_param_path': qwen}
    started = time.perf_counter()
    torch.cuda.reset_peak_memory_stats()
    stage('model_loading')
    engine = AutoModel(**options)
    stage('model_loaded')
    if not str(engine.kwargs.get('device')).startswith('cuda'):
        raise RuntimeError('ASR没有使用预期CUDA设备。')
    torch.cuda.synchronize()
    return LoadedModel(identity, engine, torch, soundfile, llm_dtype=llm_dtype), time.perf_counter() - started


def generate_chunk(model, provider, audio, rate, wav_path):
    options = dict(cache={}, language='中文' if provider == 'nano' else 'zh',
                   itn=True, use_itn=True, batch_size=1, disable_pbar=True)
    if provider == 'nano':
        options['llm_dtype'] = model.llm_dtype
        from_numpy = getattr(model.torch, 'from_numpy', None)
        if from_numpy is not None:
            import numpy as np
            try:
                return model.engine.generate(input=[from_numpy(np.ascontiguousarray(audio, dtype=np.float32))],
                                             **options), True
            except (TypeError, NotImplementedError):
                options['cache'] = {}
    else:
        options['output_timestamp'] = True
    model.soundfile.write(str(wav_path), audio, rate, subtype='PCM_16')
    return model.engine.generate(input=[str(wav_path)], **options), False


def sensevoice_timestamps(output, duration):
    """Map native millisecond intervals to the exact displayed text."""
    text = re.sub(r'<\|[^|]+\|>', '', output['text']).strip()
    if not text:
        return []
    words, pairs = output.get('words'), output.get('timestamp')
    if not isinstance(words, list) or not isinstance(pairs, list) or not words or len(words) != len(pairs):
        raise ValueError('原生词与时间区间缺失或数量不一致')

    # SentencePiece drops standalone spaces and can leave a leading marker on
    # its first token. Slice the original text so spaces and punctuation survive.
    spelling = [re.sub(r'\s+', '', word.removeprefix('▁')) if isinstance(word, str) else '' for word in words]
    visible = list(re.finditer(r'\S', text))
    if not all(spelling) or ''.join(spelling) != ''.join(char.group() for char in visible):
        raise ValueError('原生词与最终文本不一致')

    limit = duration * 1000
    previous_start = previous_end = text_offset = char_offset = 0
    result = []
    for word, pair in zip(spelling, pairs):
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                any(type(value) is not int for value in pair)):
            raise ValueError('原生时间区间不是整数毫秒')
        raw_start, raw_end = pair
        if not (0 <= raw_start < raw_end <= limit + SENSEVOICE_FRAME_MS + 1e-6):
            raise ValueError('原生时间区间越界或长度为零')
        if raw_start < previous_start or raw_end < previous_end or raw_start < previous_end - 1:
            raise ValueError('原生时间区间顺序异常')
        # Clip only to an observed boundary, including a 1 ms rounding overlap.
        start = max(raw_start, previous_end)
        end = min(raw_end / 1000.0, duration)
        if start / 1000.0 >= end:
            raise ValueError('原生时间区间落在音轨边界外')
        char_offset += len(word)
        text_end = visible[char_offset - 1].end()
        result.append({'token': text[text_offset:text_end], 'start_time': start / 1000.0, 'end_time': end})
        previous_start, previous_end, text_offset = raw_start, raw_end, text_end
    return result


def worker_limit():
    try:
        return max(1, min(2, int(os.environ.get('SOUNDQUILL_ASR_MAX_WORKERS', '2'))))
    except ValueError:
        return 2


def close_secondary(process):
    if process.scope.assigned:
        if process.scope.query()['active_processes']:
            process.scope.terminate_owned_group()
    elif process.poll() is None:
        process.terminate_suspended()
    process.wait(timeout=5)
    deadline = time.monotonic() + 5
    while process.scope.query()['active_processes'] and time.monotonic() < deadline:
        time.sleep(.05)
    process.close_owned()  # Requires the kernel's zero-active-process observation.


class SecondaryWorker:
    def __init__(self, process, folder, attempt):
        self.process, self.folder, self.attempt = process, folder, attempt
        self.status = 'running'
        self.engine = None
        self.watchdog = ProgressWatchdog(time.monotonic(), attempt, startup_seconds=90, chunk_seconds=90)

    def check(self):
        if self.process is None:
            return
        code = self.process.poll()
        if code is None:
            try:
                self.watchdog.observe(time.monotonic(), read_json(self.folder/'asr_stage.json'),
                                      read_json(self.folder/'worker-progress.json'))
                return
            except TimeoutError:
                self.status = 'timed_out'
        else:
            result = read_json(self.folder/'raw.json') if code == 0 else None
            if isinstance(result, dict) and result.get('attempt_id') == self.attempt:
                self.engine = result.get('engine')
            self.status = 'completed' if self.engine else 'failed'
        self.close()

    def close(self):
        if self.process is not None:
            close_secondary(self.process)
            self.process = None


def start_secondary(args, job_root, attempt, output, signature, indices, primary_growth):
    folder = output.parent/'secondary'
    assignment = folder/'assignment.json'
    command = [sys.executable, '-B', __file__, '--config', args.config, '--audio', args.audio,
               '--output', str(folder/'raw.json'), '--provider', args.provider, '--job-root', str(job_root),
               '--attempt-id', attempt, '--input-boundary-policy', args.input_boundary_policy,
               '--chunk-indices', str(assignment)]
    if args.input_receipt:
        command.extend(['--input-receipt', args.input_receipt])
    require_active(job_root, attempt)
    try:
        atomic_json(assignment, {'attempt_id': attempt, 'signature': signature, 'indices': indices,
                                 'primary_growth_allowance_mib': primary_growth})
        with (folder/'transcribing.log').open('wb') as log:
            # CreateProcess inherits the primary's outer JobScope. Attach to an
            # independently terminable inner scope before resuming the child.
            process = SuspendedASRProcess(command, stdout=log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, env=os.environ.copy(),
                                         creationflags=subprocess.CREATE_NO_WINDOW, persistent=True)
    except OSError:
        return None
    try:
        require_active(job_root, attempt)
        process.resume_owned()
    except InterruptedError:
        close_secondary(process)
        raise
    except OSError:
        close_secondary(process)
        return None
    return SecondaryWorker(process, folder, attempt)


def run_task(args, loaded_model=None, session_cache=None):
    job_root=Path(args.job_root or Path(args.output).parent)
    job_root.mkdir(parents=True,exist_ok=True)
    attempt_id=args.attempt_id or uuid.uuid4().hex
    if args.attempt_id is None:
        atomic_json(job_root/'asr_attempt.json',{'attempt_id':attempt_id})
    require_active(job_root,attempt_id)
    output = Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    shard = read_json(args.chunk_indices) if args.chunk_indices else None
    is_secondary = args.chunk_indices is not None
    if is_secondary and (not shard or shard.get('attempt_id') != attempt_id or args.provider != 'nano'):
        raise ValueError('无效的转写分片。')
    status_root = output.parent if is_secondary else job_root
    owned_nano = session_cache is not None and os.name == 'nt' and args.provider == 'nano'
    progress_path = output.parent/'worker-progress.json' if owned_nano or is_secondary else job_root/'asr_progress.json'
    if session_cache is not None:
        atomic_json(job_root/'asr_entry.json',{'stage':'python_entry','pid':os.getpid(),
                    'timestamp_unix_ms':int(time.time()*1000),'attempt_id':attempt_id})
    def stage(name,**fields):
        require_active(job_root,attempt_id)
        value={'stage':name,'pid':os.getpid(),'timestamp_unix_ms':int(time.time()*1000),'attempt_id':attempt_id,**fields}
        atomic_json(status_root/'asr_stage.json',value)
        with (status_root/'asr-stage-events.jsonl').open('a',encoding='utf-8') as target:
            target.write(json.dumps(value)+'\n');target.flush();os.fsync(target.fileno())
    stage('worker_entry')
    config = json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
    if args.provider == 'nano':
        check_alignment_source(config)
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
    identity = (args.provider, config.get('asr_python'), descriptor['model_path'],
                descriptor['model_config_sha256'], descriptor['model_content_sha256'], descriptor['model_revision'],
                str(Path(config['nano_code']).resolve()) if args.provider == 'nano' else None,
                descriptor.get('alignment_code_sha256'))
    if loaded_model is not None and loaded_model.identity != identity:
        raise RuntimeError('本地转写引擎或模型在运行期间发生变化，未执行转写，请重新开始。')
    if pause_boundary:
        descriptor['input_boundary']={'settings':pause_boundary.SETTINGS,'plan':windows,'code_sha256':file_sha(pause_boundary.__file__)}
    receipt=read_json(args.input_receipt) if args.input_receipt else None
    if args.input_receipt:
        if not isinstance(receipt, dict):
            raise ValueError('输入准备凭据缺失或损坏，未复用检查点。')
        if receipt.get('audio_sha256')!=descriptor['audio_sha256'] or receipt.get('frames')!=frames:
            raise ValueError('输入准备凭据与实际音轨不一致，未复用检查点。')
        bound={key:receipt.get(key) for key in ('source_sha256','strategy','audio_sha256','frames')}
        if not isinstance(receipt.get('strategy'),dict) or receipt.get('prepared_identity')!=hashlib.sha256(encode(bound)).hexdigest():
            raise ValueError('输入准备凭据的策略/帧身份不完整，未复用检查点。')
        descriptor['input_preparation']={key:receipt.get(key) for key in ('source_sha256','strategy','prepared_identity')}
    else:descriptor['input_preparation']={'mode':'legacy-unbound-v1'}
    previous=read_json(job_root/'asr_checkpoint_current.json')
    if is_secondary:
        indices = shard['indices']
        if not indices or sorted(set(indices)) != indices or any(type(i) is not int or not 0 <= i < total for i in indices):
            raise ValueError('转写分片索引无效。')
        store = ChunkStore(job_root, descriptor, attach_signature=shard['signature'])
    else:
        indices = range(total)
        store = ChunkStore(job_root, descriptor)
    def load_chunk(number):
        window = windows[number]
        return store.load(number, window['begin_frame'], window['end_frame']-window['begin_frame'], rate)
    chunks = [None] * total
    for number in indices:
        chunks[number] = load_chunk(number)
    pending = [number for number in indices if chunks[number] is None]
    resumed = len(indices) - len(pending)
    split = False
    def progress():
        completed=sum(chunk is not None for chunk in chunks)
        value = {'attempt_id':attempt_id,'completed_chunks':completed,'total_chunks':total,
                 'resumed_chunks':resumed,'checkpoint_signature':store.signature,
                 'checkpoint_configuration_changed':bool(previous and previous.get('signature')!=store.signature)}
        if owned_nano:
            value['secondary_active'] = split
            if split:
                value['primary_growth_allowance_mib'] = primary_growth_mib(torch)
        atomic_json(progress_path, value)
    progress()
    def publish(engine):
        if is_secondary:
            atomic_json(output, {'engine': engine, 'attempt_id': attempt_id})
            return
        value={'chunks':chunks,'engine':engine,'attempt_id':attempt_id,'resumed_chunks':resumed}
        if pause_boundary:value.update(input_plan=windows,input_boundary=pause_boundary.SETTINGS)
        atomic_json(output,value)
    if args.fingerprint_only:
        stage('fingerprint_ready')
        return loaded_model, False
    saved_engine=store.engine() if not is_secondary else None
    if resumed==total and saved_engine:
        stage('serializing')
        require_active(job_root,attempt_id)
        publish(saved_engine)
        stage('completed')
        return loaded_model, False
    model_reused = loaded_model is not None
    if loaded_model is None:
        if session_cache is None:
            configure_offline(output.parent / 'cache')
        def primary_headroom():
            latest = read_json(output.parent.parent/'worker-progress.json')
            if latest and latest.get('attempt_id') == attempt_id and latest.get('secondary_active'):
                return latest['primary_growth_allowance_mib']
            return shard['primary_growth_allowance_mib']
        loaded_model, load_s = load_model(config, args.provider, model_path, identity, stage,
                                         primary_headroom=primary_headroom if is_secondary else None)
        if session_cache is not None:
            import numpy
            torch = loaded_model.torch
            # The one-shot model starts each task from the post-load state.
            loaded_model.initial_rng = (random.getstate(), numpy.random.get_state(),
                                       torch.random.get_rng_state(), torch.cuda.get_rng_state(0))
    else:
        loaded_model.reset_rng()
        loaded_model.torch.cuda.reset_peak_memory_stats()
        load_s = 0.0
    torch, sf = loaded_model.torch, loaded_model.soundfile
    infer_started = time.perf_counter()
    tensor_input = False
    secondary = None

    def infer(numbers):
        nonlocal tensor_input
        with sf.SoundFile(args.audio) as source:
            for number in numbers:
                if chunks[number] is not None:
                    continue
                require_active(job_root, attempt_id)
                if secondary:
                    secondary.check()
                window = windows[number]
                begin, count = window['begin_frame'], window['end_frame'] - window['begin_frame']
                source.seek(begin)
                audio = source.read(count, dtype='float32')
                with torch.inference_mode():
                    stage('chunk_inference', chunk_index=number, total_chunks=total)
                    result, used_tensor = generate_chunk(loaded_model, args.provider, audio, rate,
                                                         output.parent/'asr_chunk.wav')
                torch.cuda.synchronize()
                require_active(job_root, attempt_id)
                if args.provider == 'sensevoice':
                    for item in result:
                        item.pop('timestamps', None)
                        try:
                            item['timestamps'] = sensevoice_timestamps(item, count / rate)
                        except ValueError as error:
                            item['timing_warning'] = str(error)
                chunks[number] = store.save(number, begin, count, rate, result)
                tensor_input |= used_tensor
                progress()
                stage('chunk_completed', chunk_index=number, total_chunks=total)

    primary_indices = pending
    secondary_indices = []
    secondary_status = 'disabled'
    admission = {}
    if owned_nano and worker_limit() == 2:
        secondary_status = 'too_few_chunks'
        if len(pending) >= 4:
            admission = secondary_memory(torch)
            available = admission['secondary_available_mib']
            secondary_status = 'memory_unavailable' if available is None else 'insufficient_memory'
            if available is not None and available >= NANO_SECONDARY_FREE_MIB:
                midpoint = (len(pending) + 1) // 2
                secondary_indices = pending[midpoint:]
                secondary = start_secondary(args, job_root, attempt_id, output, store.signature, secondary_indices,
                                            admission['primary_growth_allowance_mib'])
                secondary_status = 'launch_failed'
                if secondary:
                    primary_indices = pending[:midpoint]
                    split = True

    primary_oom = False
    try:
        if split:
            progress()
        try:
            infer(primary_indices)
        except Exception as error:
            if not (secondary and secondary.process is not None and
                    isinstance(error, getattr(torch.cuda, 'OutOfMemoryError', ()))):
                raise
            primary_oom = True
        if secondary and secondary.process is not None and not primary_oom:
            stage('waiting_secondary')
            while secondary.process is not None:
                require_active(job_root, attempt_id)
                secondary.check()
                if secondary.process is not None:
                    time.sleep(.1)
    finally:
        if secondary:
            secondary.close()

    if secondary:
        secondary_status = 'primary_oom' if primary_oom else secondary.status
        for number in secondary_indices:
            chunks[number] = load_chunk(number)
        split = False
        progress()
        if primary_oom:
            torch.cuda.empty_cache()
        infer(pending)

    alignment_hashes = descriptor.get('alignment_code_sha256', {})
    metadata = {'provider': args.provider, 'model': 'FunAudioLLM/Fun-ASR-Nano-2512' if args.provider=='nano' else 'SenseVoiceSmall', 'revision': descriptor['model_revision'],
                'funasr_version': __import__('funasr').__version__, 'torch_version': torch.__version__,
                'config_sha256': descriptor['model_config_sha256'],
                'worker_code_sha256': alignment_hashes.get('model.py'),
                'alignment': {'source':'existing-local-nano-ctc-decoder', 'method':'torchaudio.functional.forced_align',
                              'target':'final text CTC tokens', 'frame_stride_s':0.06, 'vad':False,
                              'utils_sha256':alignment_hashes['tools/utils.py'],
                              'ctc_sha256':alignment_hashes['ctc.py']} if args.provider=='nano' else
                             {'source':'existing-local-sensevoice-ctc-decoder','method':'funasr.sensevoice.ctc_forced_align',
                              'frame_stride_s':SENSEVOICE_FRAME_MS/1000.0,'vad':False},
                'timing': {'unit':'seconds','source':f'{args.provider}-local-ctc-forced-alignment','granularity':'ctc_token'},
                'load_s': load_s, 'inference_s': time.perf_counter()-infer_started,
                'torch_peak_allocated_mib': torch.cuda.max_memory_allocated()/MIB,
                'torch_peak_reserved_mib': torch.cuda.max_memory_reserved()/MIB,
                'llm_dtype': loaded_model.llm_dtype, 'tensor_input': bool(tensor_input or
                    (secondary and secondary.engine and secondary.engine['tensor_input'])),
                'worker_count': 2 if secondary else 1}
    if owned_nano:
        metadata.update(admission, secondary_status=secondary_status)
        if secondary and secondary.engine:
            metadata['secondary_worker'] = {key: secondary.engine[key] for key in (
                'load_s', 'inference_s', 'torch_peak_allocated_mib', 'torch_peak_reserved_mib', 'tensor_input')}
    if pause_boundary:
        metadata['input_boundary']={**pause_boundary.SETTINGS,'windows':len(windows),
            'unsafe_boundaries':sum(w['unsafe_boundary'] for w in windows),'inferred_frames':sum(w['end_frame']-w['begin_frame'] for w in windows)}
    if not is_secondary:
        store.engine(metadata)
    stage('serializing')
    require_active(job_root,attempt_id)
    publish(metadata)
    stage('completed')
    return loaded_model, model_reused


def run_session(cache):
    configure_offline(cache)
    parser = task_parser()
    loaded_model = None
    for line in sys.stdin.buffer:
        command = json.loads(line.decode('utf-8'))
        if not isinstance(command, list) or not all(isinstance(arg, str) for arg in command):
            raise ValueError('无效的转写工作器指令。')
        args = parser.parse_args(command)
        if not args.job_root or not args.attempt_id or len(args.attempt_id) != 32 or any(
            character not in '0123456789abcdef' for character in args.attempt_id
        ):
            raise ValueError('转写工作器指令缺少任务或尝试身份。')
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            trace_stream = None
            if os.environ.get('SOUNDQUILL_ASR_TRACE_STACK') == '1':
                try:
                    trace_stream = start_stack_diagnostics(args.output)
                except OSError:
                    pass
            try:
                loaded_model, reused = run_task(args, loaded_model, cache)
            finally:
                stop_stack_diagnostics(trace_stream)
            require_active(args.job_root, args.attempt_id)
            atomic_json(output.with_name('session-result.json'), {
                'attempt_id': args.attempt_id, 'worker_reused': reused, 'load_count': int(loaded_model is not None),
            })
        except Exception:
            try:
                with output.with_name('transcribing.log').open('a', encoding='utf-8') as log:
                    traceback.print_exc(file=log)
            except OSError:
                pass  # Keep the original failure on stderr if its attempt log is unavailable.
            raise


def main():
    if sys.argv[1:2] == ['--session']:
        parser = argparse.ArgumentParser()
        parser.add_argument('--session-cache', required=True, type=Path)
        run_session(parser.parse_args(sys.argv[2:]).session_cache)
    else:
        run_task(task_parser().parse_args())

if __name__ == '__main__':
    try:
        main()
    finally:
        stop_stack_diagnostics(_trace_stream)
