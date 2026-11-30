import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from backend import asr_worker as worker
from backend.asr_checkpoint import ProgressWatchdog, atomic_json, read_json
from backend.asr_session import publish_session_progress, session_watch_stage
from tests.test_asr_checkpoint import fake_worker_runtime, write_wave


@pytest.fixture
def nano(tmp_path, monkeypatch):
    calls, controls = fake_worker_runtime(monkeypatch)
    controls['fail'] = None
    torch, soundfile = sys.modules['torch'], sys.modules['soundfile']
    writes = []
    soundfile.write = lambda *args, **kwargs: writes.append(args)
    torch.cuda.is_bf16_supported = lambda: True
    torch.from_numpy = lambda value: SimpleNamespace(samples=value)
    monkeypatch.setitem(sys.modules, 'numpy', SimpleNamespace(
        float32='float32', ascontiguousarray=lambda samples, dtype: (samples, dtype)))
    model = tmp_path/'model'
    model.mkdir()
    (model/'config.yaml').write_text('synthetic')
    code = tmp_path/'code'
    code.mkdir()
    (code/'model.py').write_text('')
    monkeypatch.setattr(worker, 'REVIEWED_ALIGNMENT', {
        'model.py': worker.file_sha(code/'model.py'), 'tools/utils.py': 'stub', 'ctc.py': 'stub'})
    (code/'tools').mkdir()
    (code/'tools/utils.py').write_text('')
    (code/'ctc.py').write_text('')
    monkeypatch.setattr(worker, 'check_alignment_source', lambda config: None)
    monkeypatch.setattr(sys, 'path', sys.path[:])
    monkeypatch.setitem(sys.modules, 'model', SimpleNamespace())
    monkeypatch.setattr(worker, 'configure_offline', lambda cache: None)
    runtime = tmp_path/'runtime.json'
    atomic_json(runtime, {'nano_model': str(model), 'nano_code': str(code)})
    audio = tmp_path/'audio.wav'
    write_wave(audio, 80)

    def arguments(attempt='a', subfolder='primary'):
        atomic_json(tmp_path/'asr_attempt.json', {'attempt_id': attempt})
        return worker.task_parser().parse_args(['--provider', 'nano', '--job-root', str(tmp_path),
            '--attempt-id', attempt, '--config', str(runtime), '--audio', str(audio),
            '--output', str(tmp_path/subfolder/'raw.json')])

    return arguments, calls, writes, torch


@pytest.mark.parametrize('supported, reject_tensor', [(True, False), (False, True)])
def test_nano_sets_only_llm_dtype_and_prefers_tensor(nano, monkeypatch, supported, reject_tensor):
    arguments, calls, writes, torch = nano
    torch.cuda.is_bf16_supported = lambda: supported
    torch.cuda.mem_get_info = lambda: (2200 * worker.MIB, 8192 * worker.MIB)
    model = sys.modules['funasr'].AutoModel
    original_init, original_generate = model.__init__, model.generate
    kwargs = []

    def initialize(self, **options):
        kwargs.append(options)
        original_init(self, **options)

    def generate(self, **options):
        if reject_tensor and not isinstance(options['input'][0], str):
            calls.append(options)
            raise TypeError('expected a WAV path')
        return original_generate(self, **options)

    monkeypatch.setattr(model, '__init__', initialize)
    monkeypatch.setattr(model, 'generate', generate)
    args = arguments()
    worker.run_task(args)
    engine = read_json(args.output)['engine']
    dtype = 'bf16' if supported else 'fp16'
    assert kwargs[0]['llm_conf']['llm_dtype'] == engine['llm_dtype'] == dtype
    assert all(call['llm_dtype'] == dtype and call['batch_size'] == 1 for call in calls)
    assert all(not {'bf16', 'fp16'}.intersection(opts) for opts in [kwargs[0], *calls])
    assert calls[0]['input'][0].samples[1] == 'float32'
    assert engine['tensor_input'] is not reject_tensor
    assert len(writes) == (4 if reject_tensor else 0)
    torch.cuda.mem_get_info = lambda: (2199 * worker.MIB, 8192 * worker.MIB)
    atomic_json(args.config, dict(read_json(args.config), nano_revision='test-low-memory'))
    with pytest.raises(RuntimeError, match='可用显存不足'):
        worker.run_task(arguments('b', 'low-memory'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows session scheduling')
@pytest.mark.parametrize('mode', ['dual', 'startup_failure', 'partial_failure', 'primary_oom',
                                  'late_memory_drop', 'low_memory', 'missing_probe', 'limit'])
def test_owned_nano_recovers_and_keeps_one_signature(nano, tmp_path, monkeypatch, mode):
    arguments, calls, _, torch = nano
    torch.cuda.get_rng_state = lambda device: None
    torch.random = SimpleNamespace(get_rng_state=lambda: None)
    sys.modules['numpy'].random = SimpleNamespace(get_state=lambda: None)
    torch.cuda.mem_get_info = lambda: (4913 * worker.MIB, 8192 * worker.MIB)
    torch.cuda.memory_reserved = lambda: 2300 * worker.MIB
    physical = None if mode == 'missing_probe' else 3099 if mode == 'low_memory' else 3100
    samples = iter([4200, 3100, 2999]) if mode == 'late_memory_drop' else None
    monkeypatch.setattr(worker, 'physical_free_mib', lambda torch: next(samples) if samples else physical)
    monkeypatch.setenv('SOUNDQUILL_ASR_MAX_WORKERS', '1' if mode == 'limit' else '2')
    generated, selected, closed = [], [], []
    generate = worker.generate_chunk

    class OutOfMemoryError(RuntimeError):
        pass

    torch.cuda.OutOfMemoryError = OutOfMemoryError
    torch.cuda.empty_cache = lambda: generated.append('empty_cache')

    def infer(model, provider, audio, rate, wav_path):
        lane = wav_path.parent.name
        generated.append(lane)
        if mode == 'partial_failure' and lane == 'secondary' and generated.count('secondary') == 2:
            raise OutOfMemoryError('secondary OOM')
        if mode == 'primary_oom' and lane == 'primary' and generated.count('primary') == 1:
            raise OutOfMemoryError('primary OOM')
        return generate(model, provider, audio, rate, wav_path)

    monkeypatch.setattr(worker, 'generate_chunk', infer)

    class Secondary:
        status = 'failed'
        engine = None
        process = object()

        def check(self):
            if mode != 'primary_oom':
                self.process = None

        def close(self):
            self.process = None
            closed.append(True)

    def start(args, folder, attempt, output, signature, indices, primary_growth):
        selected.extend(indices)
        if mode == 'startup_failure':
            return None
        helper = Secondary()
        child = worker.task_parser().parse_args(['--config', args.config, '--audio', args.audio,
            '--output', str(output.parent/'secondary'/'raw.json'), '--provider', 'nano',
            '--job-root', str(folder), '--attempt-id', attempt, '--chunk-indices', str(output.parent/'assignment.json')])
        atomic_json(child.chunk_indices, {'attempt_id': attempt, 'signature': signature, 'indices': indices,
                                         'primary_growth_allowance_mib': primary_growth})
        if mode == 'primary_oom':
            return helper
        try:
            worker.run_task(child)
        except OutOfMemoryError:
            assert mode == 'partial_failure'
        except RuntimeError as error:
            assert mode == 'late_memory_drop' and '可用显存下降' in str(error)
        else:
            helper.engine = read_json(child.output)['engine']
            helper.status = 'completed'
        return helper

    monkeypatch.setattr(worker, 'start_secondary', start)
    args = arguments()
    worker.run_task(args, session_cache=tmp_path/'cache')
    raw = read_json(args.output)
    signature = read_json(tmp_path/'asr_checkpoint_current.json')['signature']
    assert selected == ([] if mode in ('low_memory', 'missing_probe', 'limit') else [2, 3])
    assert len(calls) == 4
    assert [chunk['offset'] for chunk in raw['chunks']] == [0, 20, 40, 60]
    assert raw['engine']['secondary_status'] == dict(dual='completed', partial_failure='failed',
        startup_failure='launch_failed', primary_oom='primary_oom', low_memory='insufficient_memory',
        missing_probe='memory_unavailable', late_memory_drop='failed', limit='disabled')[mode]
    assert raw['engine']['worker_count'] == (2 if closed else 1)
    assert ('empty_cache' in generated) == (mode == 'primary_oom')
    resumed = arguments('b', 'resumed')
    worker.run_task(resumed)
    assert read_json(resumed.output)['resumed_chunks'] == 4
    assert read_json(tmp_path/'asr_checkpoint_current.json')['signature'] == signature
    assert len(calls) == 4


def test_session_progress_merges_current_slices_once(tmp_path):
    output = tmp_path/'attempt'/'raw.json'
    main = output.with_name('worker-progress.json')
    second = output.parent/'secondary'/'worker-progress.json'
    common = {'attempt_id': 'a', 'checkpoint_signature': 'same', 'total_chunks': 4}
    atomic_json(main, dict(common, secondary_active=True, completed_chunks=1))
    atomic_json(second, dict(common, checkpoint_signature='old', completed_chunks=1))
    saved = publish_session_progress(output, tmp_path, 'a', None)
    assert saved['completed_chunks'] == 1
    atomic_json(second, dict(common, completed_chunks=1))
    saved = publish_session_progress(output, tmp_path, 'a', saved)
    assert saved['completed_chunks'] == 2
    atomic_json(main, dict(common, secondary_active=False, completed_chunks=3))
    saved = publish_session_progress(output, tmp_path, 'a', saved)
    assert saved == read_json(tmp_path/'asr_progress.json') == dict(common, completed_chunks=3)


def test_secondary_startup_retains_its_own_timeout_while_primary_waits(tmp_path):
    output = tmp_path/'attempt'/'raw.json'
    primary = tmp_path/'asr_stage.json'
    secondary = output.parent/'secondary'/'asr_stage.json'
    outer = ProgressWatchdog(0, 'a')
    inner = ProgressWatchdog(0, 'a', startup_seconds=90)
    atomic_json(primary, {'attempt_id': 'a', 'stage': 'chunk_completed', 'pid': 1})
    outer.observe(15, session_watch_stage(output, tmp_path, 'a'))
    atomic_json(primary, {'attempt_id': 'a', 'stage': 'waiting_secondary', 'pid': 1})
    outer.observe(16, session_watch_stage(output, tmp_path, 'a'))
    atomic_json(secondary, {'attempt_id': 'a', 'stage': 'model_loading', 'pid': 2})
    child_stage = session_watch_stage(output, tmp_path, 'a')
    assert child_stage['pid'] == 2
    inner.observe(70, child_stage)
    outer.observe(70, child_stage)
    outer.observe(161, child_stage)
    with pytest.raises(TimeoutError, match='model_loading'):
        inner.observe(161, child_stage)


@pytest.mark.skipif(os.name != 'nt', reason='Requires a Windows process handle')
def test_secondary_assignment_failure_confirms_suspended_child_exit(monkeypatch, tmp_path):
    from backend.asr_process_observer import WindowsQuery
    from backend.windows_asr_job import JobScope

    def refuse_assignment(self, handle):
        raise OSError('test refusal before assignment')

    monkeypatch.setattr(JobScope, 'assign', refuse_assignment)
    marker = tmp_path/'unexpected-execution'
    with open(os.devnull, 'wb') as sink:
        process = worker.SuspendedASRProcess([sys.executable, '-c',
            f'from pathlib import Path; Path({str(marker)!r}).touch()'], stdin=subprocess.DEVNULL,
            stdout=sink, stderr=subprocess.STDOUT, env=os.environ.copy(), persistent=True)
    assert process.launch_error == 'job_assignment_failed'
    query = WindowsQuery()
    handle = query.open(process.pid)
    try:
        worker.close_secondary(process)
        assert query.state(handle)['wait_result'] == 0
        assert process.scope.closed and not marker.exists()
    finally:
        query.close(handle)
