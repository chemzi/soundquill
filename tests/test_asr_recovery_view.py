"""Read-only user-facing recovery state; no process/model execution."""
import json,threading,time
from types import SimpleNamespace
import pytest
from test_asr_late_recovery import failed

def test_view_resolved_requires_durable_proof_and_keeps_failed_history(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch)
    assert m.recover_failed_asr_owner(j,o,seconds=.1)
    before={path:path.read_bytes() for path in (m.DATA/'asr-gates').glob('*.json')}
    public=m.save(j);view=m.asr_recovery_view(public)
    assert view['status']=='resolved' and view['scope_resolved'] and view['can_start_new_task']
    assert public['state']=='failed' and public['error']=='AccessDenied; cancellation failed'
    assert 'asr_recovery' not in j
    assert before=={path:path.read_bytes() for path in before}

@pytest.mark.parametrize('fault',['proof','audit','legacy','digest','pending'])
def test_missing_or_incomplete_durable_evidence_never_shows_recovered(tmp_path,monkeypatch,fault):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);assert m.recover_failed_asr_owner(j,o,seconds=.1)
    if fault=='proof':next(j['folder'].rglob('exit-proof.json')).write_text('{}')
    elif fault=='audit':next((m.DATA/'asr-gates').glob('*.json')).write_text('[]')
    elif fault=='legacy':
        path=m.DATA/'asr-exit-unconfirmed.json';value=json.loads(path.read_text());value['status']='pending';path.write_text(json.dumps(value))
    elif fault=='digest':j['asr_exit_proof_sha256']='b'*64
    elif fault=='pending':j['asr_exit_guard_pending']=True
    view=m.asr_recovery_view(m.save(j))
    assert not view['scope_resolved'] and not view['can_start_new_task'] and view['status']=='unconfirmed'

def test_own_exit_proof_cannot_hide_another_unknown_gate(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);assert m.recover_failed_asr_owner(j,o,seconds=.1)
    m.unconfirmed_asr['lost']=None
    view=m.asr_recovery_view(m.save(j))
    assert view['status']=='resolved_blocked' and view['scope_resolved'] and not view['can_start_new_task']

def test_checking_is_same_live_owner_bounded_and_get_never_runs_recovery(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    j['thread']=SimpleNamespace(is_alive=lambda:True);o.failed_recovery_deadline=time.monotonic()+.5
    monkeypatch.setattr(o,'observe',lambda:pytest.fail('GET must not observe or resume recovery'))
    view=m.asr_recovery_view(m.save(j));assert view['status']=='checking' and 0<view['poll_remaining_ms']<=500
    o.failed_recovery_deadline=time.monotonic()-1
    assert m.asr_recovery_view(m.save(j))['status']=='unconfirmed'
    m.unconfirmed_asr[j['id']]=None
    assert m.asr_recovery_view(m.save(j))['poll_remaining_ms']==0

def test_candidate_default_storage_stays_in_its_data_directory(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch)
    monkeypatch.delenv('SOUNDQUILL_DATA_DIR',raising=False)
    assert m.new_storage_root()==m.DATA

@pytest.mark.parametrize('changed',['attempt','pending'])
def test_stale_response_snapshot_cannot_claim_recovery_after_durable_generation_change(tmp_path,monkeypatch,changed):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);assert m.recover_failed_asr_owner(j,o,seconds=.1)
    stale=m.save(j)
    with m.db() as con:
        current=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
        if changed=='attempt':current['asr_attempt_id']='b'*32
        else:current['asr_exit_guard_pending']=True
        con.execute('UPDATE jobs SET metadata=?',(json.dumps(current),))
    view=m.asr_recovery_view(stale)
    assert view['status']=='unconfirmed' and not view['can_start_new_task']
