"""Drive the worker command stream with synthetic media and a stub ASR runtime."""
import io
import json
import os
import random
import sys
from types import SimpleNamespace

import pytest

from backend import asr_worker
from backend.asr_checkpoint import atomic_json, read_json
from tests.test_asr_checkpoint import fake_worker_runtime, write_wave


def job_command(root, runtime, attempt):
    root.mkdir()
    audio = root / 'audio.wav'
    write_wave(audio, 1)
    atomic_json(root / 'asr_attempt.json', {'attempt_id': attempt})
    output = root / 'outputs' / 'raw.json'
    return ['--config', str(runtime), '--audio', str(audio), '--output', str(output),
            '--provider', 'sensevoice', '--job-root', str(root), '--attempt-id', attempt], output


@pytest.fixture
def session(tmp_path, monkeypatch):
    calls, controls = fake_worker_runtime(monkeypatch)
    controls['fail'] = None
    array_rng, cpu_rng, gpu_rng = (random.Random(seed) for seed in range(3))
    monkeypatch.setitem(sys.modules, 'numpy', SimpleNamespace(random=SimpleNamespace(
        get_state=array_rng.getstate, set_state=array_rng.setstate)))
    torch = sys.modules['torch']
    torch.random = SimpleNamespace(get_rng_state=cpu_rng.getstate, set_rng_state=cpu_rng.setstate)
    torch.cuda.get_rng_state = lambda device: gpu_rng.getstate()
    torch.cuda.set_rng_state = lambda state, device: gpu_rng.setstate(state)
    controls['draws'] = []
    engine = sys.modules['funasr'].AutoModel
    generate = engine.generate

    def sample(self, **options):
        controls['draws'].append(tuple(rng.random() for rng in (random, array_rng, cpu_rng, gpu_rng)))
        return generate(self, **options)

    monkeypatch.setattr(engine, 'generate', sample)
    model = tmp_path / 'model'
    model.mkdir()
    (model / 'config.yaml').write_text('synthetic model', encoding='utf-8')
    (model / 'weights.bin').write_bytes(b'original weights')
    runtime = tmp_path / 'runtime.json'
    atomic_json(runtime, {'sensevoice_model': str(model)})
    monkeypatch.setattr(sys, 'argv', ['asr_worker.py', '--session', '--session-cache', str(tmp_path / 'cache')])
    monkeypatch.delenv('SOUNDQUILL_ASR_TRACE_STACK', raising=False)
    for name in ('HF_HOME', 'HUGGINGFACE_HUB_CACHE', 'MODELSCOPE_CACHE', 'TORCH_HOME', 'NUMBA_CACHE_DIR',
                 'MPLCONFIGDIR', 'XDG_CACHE_HOME', 'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE',
                 'HF_HUB_DISABLE_TELEMETRY', 'PYTHONDONTWRITEBYTECODE', 'PIP_NO_INDEX'):
        monkeypatch.setenv(name, '')

    def run(commands):
        body = ''.join(json.dumps(command, ensure_ascii=False) + '\n' for command in commands)
        with io.TextIOWrapper(io.BytesIO(body.encode('utf-8')), encoding='utf-8') as commands_in:
            monkeypatch.setattr(sys, 'stdin', commands_in)
            asr_worker.main()

    return runtime, model, calls, controls, run


def test_session_reuses_the_model_with_an_independent_attempt_and_chunk_cache(tmp_path, session):
    runtime, _, calls, controls, run = session
    roots = [tmp_path / 'first', tmp_path / '第二次']
    attempts = ['a' * 32, 'b' * 32]
    commands, outputs = zip(*(job_command(root, runtime, attempt) for root, attempt in zip(roots, attempts)))
    run(commands)
    assert [read_json(output.with_name('session-result.json')) for output in outputs] == [
        {'attempt_id': attempts[0], 'worker_reused': False, 'load_count': 1},
        {'attempt_id': attempts[1], 'worker_reused': True, 'load_count': 1},
    ]
    assert controls['loads'] == 1
    assert controls['draws'][0] == controls['draws'][1]
    assert len(calls) == 2
    assert calls[0]['cache'] == calls[1]['cache'] == {}
    assert calls[0]['cache'] is not calls[1]['cache']
    assert all(call['batch_size'] == 1 for call in calls)
    assert all(call['output_timestamp'] and call['language'] == 'zh' and call['use_itn'] for call in calls)
    assert [call['input'] for call in calls] == [[str(output.with_name('asr_chunk.wav'))] for output in outputs]
    stages = []
    for root, output, attempt in zip(roots, outputs, attempts):
        assert read_json(root / 'asr_entry.json')['attempt_id'] == attempt
        assert read_json(output)['attempt_id'] == attempt
        assert read_json(root / 'asr_progress.json')['completed_chunks'] == 1
        rows = [json.loads(line) for line in (root / 'asr-stage-events.jsonl').read_text().splitlines()]
        assert {row['attempt_id'] for row in rows} == {attempt}
        stages.append([row['stage'] for row in rows])
    assert 'imports' in stages[0] and 'model_loading' in stages[0]
    assert stages[1] == ['worker_entry', 'fingerprinting', 'chunk_inference', 'chunk_completed',
                         'serializing', 'completed']
    assert read_json(outputs[1])['engine']['load_s'] == 0


def test_session_checks_model_bytes_before_reusing_and_stops_after_failure(tmp_path, session, monkeypatch):
    from funasr import AutoModel

    runtime, model, calls, controls, run = session
    weights = model / 'weights.bin'
    original = weights.stat()
    generate = AutoModel.generate

    def change_model_after_inference(self, **options):
        result = generate(self, **options)
        weights.write_bytes(b'modified weights')
        os.utime(weights, ns=(original.st_atime_ns, original.st_mtime_ns))
        return result

    monkeypatch.setattr(AutoModel, 'generate', change_model_after_inference)
    roots = [tmp_path / name for name in ('first', 'second', 'third')]
    commands, outputs = zip(*(job_command(root, runtime, c * 32) for root, c in zip(roots, 'abc')))
    with pytest.raises(RuntimeError, match='本地转写引擎或模型在运行期间发生变化'):
        run(commands)
    assert controls['loads'] == len(calls) == 1
    assert outputs[0].with_name('session-result.json').is_file()
    assert not outputs[1].exists()
    assert not outputs[1].with_name('session-result.json').exists()
    assert '本地转写引擎或模型在运行期间发生变化' in outputs[1].with_name('transcribing.log').read_text(encoding='utf-8')
    assert not (roots[2] / 'asr_entry.json').exists()


def test_session_does_not_treat_a_requested_missing_receipt_as_legacy_input(tmp_path, session):
    runtime, _, calls, controls, run = session
    root = tmp_path / 'job'
    command, output = job_command(root, runtime, 'a' * 32)
    command.extend(['--input-receipt', str(root / 'missing-receipt.json')])
    with pytest.raises(ValueError, match='输入准备凭据缺失或损坏'):
        run([command])
    assert controls['loads'] == len(calls) == 0
    assert not output.with_name('session-result.json').exists()
    assert not (root / 'asr_checkpoint_current.json').exists()
