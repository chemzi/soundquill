"""Exercise Windows ASR ownership through the backend with a local worker stub."""
import asyncio
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time
from types import SimpleNamespace
import wave

import pytest

from backend.asr_checkpoint import atomic_json, read_json
from backend.asr_process_observer import WindowsQuery
from backend.asr_session import ASRSessionPool
from backend.audio_proxy import AudioProxyService
from backend.initialization import SENSEVOICE_REQUIRED_FILES
from backend.project_reads import ProjectReads


pytestmark = [
    pytest.mark.skipif(os.name != 'nt', reason='Requires Windows JobScope'),
    pytest.mark.skipif(not all(shutil.which(tool) for tool in ('ffmpeg', 'ffprobe')),
                       reason='Requires local FFmpeg media preparation'),
]

WORKER = r"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

from asr_checkpoint import atomic_json
from windows_asr_job import SuspendedASRProcess

session = argparse.ArgumentParser()
session.add_argument('--session', action='store_true', required=True)
session.add_argument('--session-cache', required=True)
session.parse_args()
task = argparse.ArgumentParser()
for key in ('config', 'audio', 'output', 'provider', 'job-root', 'attempt-id', 'input-receipt'):
    task.add_argument('--' + key, required=True)

loaded = False
for line in sys.stdin.buffer:
    args = task.parse_args(json.loads(line.decode('utf-8')))
    root = Path(args.job_root)
    output = Path(args.output)
    identity = {'attempt_id': args.attempt_id, 'pid': os.getpid()}
    atomic_json(root/'asr_entry.json', dict(identity, stage='python_entry'))
    reused = loaded
    loaded = True
    atomic_json(root/'asr_stage.json', dict(identity, stage='chunk_inference'))
    with wave.open(args.audio, 'rb') as audio:
        if audio.readframes(1) == b'\x01\x00':
            with open(os.devnull, 'wb') as sink:
                child = SuspendedASRProcess([sys.executable, '-c', 'import time; time.sleep(20)'],
                    stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT,
                    env=os.environ.copy(), creationflags=subprocess.CREATE_NO_WINDOW, persistent=True)
            child.resume_owned()
            atomic_json(root/'stub-descendant.json', {'pid': child.pid, 'scope': child.scope.query()})
            child.wait()
            child.close_owned()
    progress = output.with_name('worker-progress.json') if args.provider == 'nano' else root/'asr_progress.json'
    if os.environ.get('SOUNDQUILL_TEST_PROGRESS_RACE') == '1':
        atomic_json(progress, dict(identity, completed_chunks=0, total_chunks=1))
        deadline = time.monotonic() + 5
        while not output.with_name('publish-final-progress').exists():
            if time.monotonic() > deadline:
                raise TimeoutError('test did not release final progress')
            time.sleep(.02)
    atomic_json(progress, dict(identity, completed_chunks=1, total_chunks=1))
    atomic_json(output, {
        'attempt_id': args.attempt_id, 'engine': {'provider': args.provider},
        'chunks': [{'offset': 0, 'duration': 1, 'output': [{'text': 'Synthetic sample.'}]}],
    })
    atomic_json(root/'asr_stage.json', dict(identity, stage='completed'))
    atomic_json(output.with_name('session-result.json'), {
        'attempt_id': args.attempt_id, 'worker_reused': reused, 'load_count': 1,
    })
"""


def until(probe, description, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(.02)
    pytest.fail(f'Waited for {description}')


@pytest.fixture
def isolated_backend(tmp_path, monkeypatch):
    module = importlib.import_module('backend.app')
    data = tmp_path/'data'
    data.mkdir()
    for name, value in {
        'DATA': data, 'jobs': {}, 'summary_runs': {}, 'unconfirmed_asr': {},
        'asr_sessions': ASRSessionPool(), 'asr_shutdown_requested': threading.Event(),
        'gpu_lock': threading.Lock(), 'audio_proxy_service': AudioProxyService(module.binary),
        'project_reads': ProjectReads(lambda: data, lambda: module.jobs, module.asr_gate_lock, module.public_job),
    }.items():
        monkeypatch.setattr(module, name, value)
    # Lifespan still runs its ASR logic. Other services add no tasks to this fixture.
    for name in ('analysis_service', 'workflow_service', 'reader_service'):
        monkeypatch.setattr(module, name, SimpleNamespace(recover=lambda: None, shutdown=lambda: None))
    worker = tmp_path/'worker.py'
    worker.write_text(WORKER, encoding='utf-8')
    shutil.copyfile(Path(module.__file__).with_name('asr_checkpoint.py'), tmp_path/'asr_checkpoint.py')
    shutil.copyfile(Path(module.__file__).with_name('windows_asr_job.py'), tmp_path/'windows_asr_job.py')
    monkeypatch.setattr(module, 'ASR_WORKER', worker)
    runtime = tmp_path/'runtime.json'
    model = tmp_path/'model'
    model.mkdir()
    for name in SENSEVOICE_REQUIRED_FILES:
        (model/name).write_bytes(b'synthetic')
    code = tmp_path/'nano-code'
    (code/'tools').mkdir(parents=True)
    for relative in ('model.py', 'tools/utils.py', 'ctc.py'):
        (code/relative).write_text('synthetic', encoding='utf-8')
    config = {'asr_python': sys.executable, 'nano_model': str(model), 'nano_code': str(code),
              'sensevoice_model': str(model), 'nano_revision': 'first'}
    atomic_json(runtime, config)
    monkeypatch.setenv('SOUNDQUILL_CONFIG_PATH', str(runtime))
    monkeypatch.setenv('SOUNDQUILL_ASR_IDLE_TIMEOUT_S', '30')
    try:
        yield module, runtime, config
    finally:
        for job in module.jobs.values():
            if job['thread'].is_alive():
                job['cancel_event'].set()
                job['thread'].join(12)
        module.asr_sessions.shutdown()
        module.audio_proxy_service.shutdown()
        module.project_reads.close()


def start_job(module, name, provider='sensevoice', *, slow=False):
    source = module.DATA.parent/(name + '.wav')
    with wave.open(str(source), 'wb') as audio:
        audio.setparams((1, 2, 16000, 16000, 'NONE', 'not compressed'))
        audio.writeframes((b'\x01\x00' if slow else b'\0\0') * 16000)
    identifier = module.import_native_media({'path': str(source), 'provider': provider})['id']
    return module.jobs[identifier]


def finish_job(module, job, state='completed'):
    job['thread'].join(12)
    assert not job['thread'].is_alive()
    public = module.get_job(job['id'])
    assert public['state'] == state, public.get('error')
    return public


def completed(module, name, provider='sensevoice'):
    job = start_job(module, name, provider)
    public = finish_job(module, job)
    assert public['transcript']['text'] == 'Synthetic sample.'
    assert public['transcript']['engine']['provider'] == provider
    assert public['worker_load_count'] == 1
    assert public['asr_exit_guard_pending'] is False
    assert not module.asr_blocked()
    pid = read_json(job['folder']/'asr_entry.json')['pid']
    return job, pid, public['worker_reused']


def attempt_folder(job):
    return job['folder']/'asr-attempts'/job['asr_attempt_id']


def event(job, name):
    log = attempt_folder(job)/'cancel-process-events.jsonl'
    if not log.is_file():
        return None
    for line in log.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row['event'] == name:
            return row
    return None


def verified_exit(evidence):
    assert evidence['tree_complete'] is True
    assert evidence['all_observed_exited'] is True
    assert evidence['issues'] == []
    assert evidence['job']['assigned_before_resume'] is True
    assert evidence['job']['kill_on_backend_exit'] is True
    assert evidence['job']['active_processes'] == 0


def test_second_job_reuses_worker_and_provider_and_config_changes_replace_it(isolated_backend, record_property):
    module, runtime, config = isolated_backend
    first, first_pid, reused = completed(module, 'first')
    assert reused is False
    second, second_pid, reused = completed(module, 'second')
    assert second_pid == first_pid and reused is True
    assert event(second, 'owned_session_reused')['resumed'] is True

    third, third_pid, reused = completed(module, 'different-provider', 'nano')
    assert third_pid != first_pid and reused is False
    verified_exit(event(second, 'session_retired'))

    atomic_json(runtime, dict(config, nano_revision='changed'))
    fourth, fourth_pid, reused = completed(module, 'different-config', 'nano')
    assert fourth_pid != third_pid and reused is False
    verified_exit(event(third, 'session_retired'))
    record_property('attempts', json.dumps([
        {'provider': job['provider'], 'worker_pid': pid, 'worker_reused': job['worker_reused'],
         'load_count': job['worker_load_count'], 'elapsed_s': round(job['elapsed_s'], 3),
         'attempt_ready_ms': event(job, 'session_attempt_ready')['elapsed_ms']}
        for job, pid in ((first, first_pid), (second, second_pid), (third, third_pid), (fourth, fourth_pid))
    ]))


def test_short_idle_timeout_confirms_scope_exit_and_new_process(isolated_backend, monkeypatch, record_property):
    module, _, _ = isolated_backend
    monkeypatch.setenv('SOUNDQUILL_ASR_IDLE_TIMEOUT_S', '.1')
    first, first_pid, reused = completed(module, 'idle')
    assert reused is False
    retirement = until(lambda: event(first, 'session_retired'), 'idle scope retirement')
    verified_exit(retirement)
    _, next_pid, reused = completed(module, 'after-idle')
    assert next_pid != first_pid and reused is False
    record_property('scope', json.dumps(retirement['job']))
    record_property('idle_timeout_s', '.1')


def test_nano_ready_ack_flushes_final_progress(isolated_backend, monkeypatch):
    module, _, _ = isolated_backend
    monkeypatch.setenv('SOUNDQUILL_TEST_PROGRESS_RACE', '1')
    publish = module.publish_session_progress
    released = False

    def finish_between_progress_and_ready(output, job_root, attempt, previous):
        nonlocal released
        snapshot = publish(output, job_root, attempt, previous)
        if not released and snapshot and snapshot['completed_chunks'] == 0:
            output.with_name('publish-final-progress').touch()
            until(output.with_name('session-result.json').is_file, 'final worker acknowledgement')
            released = True
        return snapshot

    monkeypatch.setattr(module, 'publish_session_progress', finish_between_progress_and_ready)
    job, _, _ = completed(module, 'final-progress', 'nano')
    assert released
    assert module.get_job(job['id'])['progress']['completed_chunks'] == 1


def test_cancel_reused_worker_kills_owned_descendants_before_next_task(isolated_backend, record_property):
    module, _, _ = isolated_backend
    _, warm_pid, _ = completed(module, 'warm')
    active = start_job(module, 'slow', slow=True)
    child = until(lambda: read_json(active['folder']/'stub-descendant.json'), 'owned ASR descendant')
    assert child['scope']['assigned_before_resume'] and child['scope']['kill_on_backend_exit']
    assert read_json(active['folder']/'asr_entry.json')['pid'] == warm_pid
    assert module.get_job(active['id'])['asr_stage'] == 'chunk_inference'
    query = WindowsQuery()
    child_handle = query.open(child['pid'])
    try:
        cancel_started = time.perf_counter()
        assert module.cancel(active['id'])['state'] == 'cancelling'
        public = finish_job(module, active, 'cancelled')
        cancel_elapsed = time.perf_counter() - cancel_started
        assert not public['exports']
        assert public['asr_exit_proof_sha256']
        proof = read_json(attempt_folder(active)/'exit-proof.json')
        assert proof['cancel_requested'] is True
        verified_exit(proof['evidence'])
        assert query.state(child_handle)['wait_result'] == 0
        assert not module.asr_blocked()
    finally:
        query.close(child_handle)

    _, fresh_pid, reused = completed(module, 'after-cancel')
    assert fresh_pid != warm_pid and reused is False
    record_property('scope', json.dumps(proof['evidence']['job']))
    record_property('cancel_elapsed_s', round(cancel_elapsed, 3))
    record_property('cancelled_worker_pid', warm_pid)
    record_property('fresh_worker_pid', fresh_pid)


@pytest.mark.parametrize('active', [False, True], ids=['idle', 'active'])
def test_lifespan_shutdown_drains_the_owned_scope(isolated_backend, active, record_property):
    module, _, _ = isolated_backend

    async def exercise():
        async with module.lifespan(module.app):
            if not active:
                job, _, _ = completed(module, 'before-shutdown')
                return job
            job = start_job(module, 'shutdown-during-inference', slow=True)
            until(lambda: read_json(job['folder']/'stub-descendant.json'), 'active ASR descendant')
            return job

    job = asyncio.run(exercise())
    if active:
        public = finish_job(module, job, 'cancelled')
        assert public['asr_exit_proof_sha256']
        evidence = read_json(attempt_folder(job)/'exit-proof.json')['evidence']
    else:
        evidence = event(job, 'session_retired')
    verified_exit(evidence)
    record_property('scope', json.dumps(evidence['job']))
    assert module.asr_shutdown_requested.is_set()
    assert not module.asr_blocked()
