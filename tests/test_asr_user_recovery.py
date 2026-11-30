import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.asr_session import ASRSessionPool
from test_asr_late_recovery import failed


def recovery_client(module):
    return TestClient(module.app, base_url='http://localhost')


def session_headers(client):
    session = client.post('/api/session', headers={'Origin': 'http://localhost:1420', 'X-SoundQuill-Bootstrap': '1'})
    return {'X-SoundQuill-Session': session.json()['capability']}


def test_restart_requires_explicit_clear_and_keeps_audit_after_delete(tmp_path, monkeypatch):
    m, job, process, observer, query, scope, closed = failed(tmp_path, monkeypatch)
    monkeypatch.setattr(m, 'asr_sessions', ASRSessionPool())
    job.update(name='fake.wav', extension='.wav', provider='nano')
    m.save(job)
    (job['folder'] / 'input.wav').write_bytes(b'synthetic input')
    checkpoint = job['folder'] / 'audio.wav'
    checkpoint.write_bytes(b'synthetic checkpoint')
    m.jobs.clear()
    m.unconfirmed_asr.clear()
    monkeypatch.setattr(m, 'require_asr', lambda provider: None)
    monkeypatch.setattr(m, 'process_job', lambda job: None)

    base = f"/api/jobs/{job['id']}"
    clear = base + '/asr-recovery/clear'
    upload = {'file': ('new.wav', b'synthetic input')}
    with recovery_client(m) as client:
        headers = session_headers(client)
        assert m.unconfirmed_asr == {job['id']: None}
        assert client.get(base, headers=headers).json()['asr_recovery']['status'] == 'unconfirmed'
        assert client.post(clear).status_code == 401
        assert client.post('/api/jobs', headers=headers, files=upload).status_code == 409
        assert client.delete(base, headers=headers).status_code == 409
        assert not client.get(base + '/resume-info', headers=headers).json()['available']

        response = client.post(clear, headers=headers)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['state'] == 'failed' and result['error'] == job['error']
        assert not result['asr_exit_guard_pending'] and not result['asr_exit_unconfirmed']
        assert result['asr_recovery']['can_start_new_task']
        for path in (m.DATA / 'asr-gates' / (observer.attempt_id + '.json'),
                     m.DATA / 'asr-exit-unconfirmed.json'):
            marker = json.loads(path.read_text(encoding='utf-8'))
            assert marker['status'] == 'user_cleared'
            assert marker['reason'] == 'user_confirmed_process_stopped'
            assert marker['cleared_at'] == result['asr_recovery_cleared_at']
        info = client.get(base + '/resume-info', headers=headers).json()
        assert info['available'] and info['audio_available']
        assert client.delete(base, headers=headers).status_code == 200
        assert not m.asr_blocked() and checkpoint.read_bytes() == b'synthetic checkpoint'
        assert client.post('/api/jobs', headers=headers, files=upload).status_code == 200
        # Keep this synthetic queued job out of the fixture's real shutdown loop.
        m.jobs.clear()


@pytest.mark.parametrize('active', ['queued', 'durable', 'launcher', 'scope', 'descendant', 'pool'])
def test_live_asr_prevents_manual_clear(tmp_path, monkeypatch, active):
    m, job, process, observer, query, scope, closed = failed(tmp_path, monkeypatch)
    pool = ASRSessionPool()
    monkeypatch.setattr(m, 'asr_sessions', pool)
    if active == 'queued':
        m.jobs['other'] = {'state': 'queued'}
    elif active == 'durable':
        m.save({'id': 'publishing', 'state': 'running', 'stage': 'transcribing'})
        m.jobs['publishing'] = {'state': 'completed', 'process': process}
        pool.retirement_failed = True
    elif active == 'launcher':
        process.poll = lambda: None
        m.unconfirmed_asr[job['id']] = process
    elif active == 'scope':
        scope.active = 1
    elif active == 'descendant':
        state = query.state
        query.state = lambda handle: ({**state(handle), 'wait_result': 258} if handle == 22 else state(handle))
    else:
        pool._idle = SimpleNamespace(poll=lambda: None)
        pool.retirement_failed = True
    monkeypatch.setattr(m.app.state, 'session_capability', 'local-test', raising=False)
    client = recovery_client(m)
    response = client.post(f"/api/jobs/{job['id']}/asr-recovery/clear",
                           headers={'X-SoundQuill-Session': 'local-test'})
    assert response.status_code == 409, response.text
    assert response.json()['detail'] == '当前仍有转写进程在运行，请先等待其退出后再解除锁定。'
    assert m.asr_blocked() and not closed


def test_clears_legacy_marker_and_other_stale_jobs(tmp_path, monkeypatch):
    m, job, process, observer, query, scope, closed = failed(tmp_path, monkeypatch)
    pool = ASRSessionPool()
    pool.retirement_failed = True
    monkeypatch.setattr(m, 'asr_sessions', pool)
    legacy = m.DATA / 'asr-exit-unconfirmed.json'
    m.atomic_json(legacy, {'reason': 'process_scope_unconfirmed', 'attempt_id': observer.attempt_id})
    other = {'id': 'other', 'state': 'failed', 'stage': 'failed', 'error': 'another failed cancellation',
             'asr_attempt_id': 'b' * 32, 'asr_exit_unconfirmed': True}
    m.save(other)
    m.unconfirmed_asr[other['id']] = None
    assert m.asr_blocked()

    cleared = m.clear_asr_recovery(job['id'])
    assert cleared['asr_recovery']['status'] == 'user_cleared'
    assert m.lookup(other['id'])['error'] == other['error']
    assert not m.lookup(other['id'])['asr_exit_unconfirmed']
    assert json.loads(legacy.read_text())['job_id'] == job['id']
    assert json.loads(legacy.read_text())['status'] == 'user_cleared'
    assert json.loads((m.DATA / 'asr-gates' / ('b' * 32 + '.json')).read_text())['status'] == 'user_cleared'
    assert not m.unconfirmed_asr and not m.asr_blocked() and closed and observer.closed


def test_failed_audit_write_keeps_guard_and_can_be_retried(tmp_path, monkeypatch):
    m, job, process, observer, query, scope, closed = failed(tmp_path, monkeypatch)
    real_write = m.atomic_json

    def write(path, value):
        if path.name == 'asr-exit-unconfirmed.json':
            raise OSError('synthetic audit write failure')
        real_write(path, value)

    monkeypatch.setattr(m, 'atomic_json', write)
    with pytest.raises(m.HTTPException) as error:
        m.clear_asr_recovery(job['id'])
    assert error.value.status_code == 503
    assert m.asr_blocked() and m.lookup(job['id'])['asr_exit_unconfirmed']
    monkeypatch.setattr(m, 'atomic_json', real_write)
    m.clear_asr_recovery(job['id'])
    assert not m.asr_blocked()


def test_deleting_cleared_job_still_verifies_historical_proof(tmp_path, monkeypatch):
    m, job, process, observer, query, scope, closed = failed(tmp_path, monkeypatch)
    verified_attempt = job['asr_attempt_id']
    assert m.recover_failed_asr_owner(job, observer, seconds=0)
    audit = m.DATA / 'asr-gates' / (verified_attempt + '.json')
    original_audit = audit.read_bytes()
    job.update(asr_attempt_id='b' * 32, asr_exit_unconfirmed=True, asr_exit_guard_pending=True)
    m.save(job)
    m.unconfirmed_asr[job['id']] = None
    m.clear_asr_recovery(job['id'])
    assert m.delete_file_record(job['id'])['status'] == 'deleted'
    assert audit.read_bytes() == original_audit and not m.asr_blocked()

    # A deleted record still needs the exact retained proof.
    proof = job['folder'] / 'asr-attempts' / verified_attempt / 'exit-proof.json'
    proof.write_text('{}')
    assert m.asr_blocked()
