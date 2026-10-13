"""Late owned Job exit, immutable failure and finite recovery; no models."""
import json,os,subprocess,sys,threading,time
from pathlib import Path
import pytest
from test_asr_job_scope import fixture
from backend.asr_process_observer import ObservedASR
from backend.windows_asr_job import SuspendedASRProcess
from backend.external_process import spawn

def failed(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'asr_shutdown_requested',threading.Event())
    o.cancel_started=True;o.tool_failed=True
    j.update(state='failed',stage='failed',error='AccessDenied; cancellation failed')
    m.retain_unconfirmed_asr(j,o);m.save(j)
    monkeypatch.setattr(m,'terminate_owned',lambda *a,**k:pytest.fail('Recovery must not terminate'))
    return m,j,p,o,q,s,c

def test_complete_late_exit_unblocks_but_preserves_failed_and_lease(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch)
    lease=j['folder']/'asr_cancel.json';lease.write_text(json.dumps({'attempt_id':o.attempt_id}))
    before=lease.read_bytes()
    assert m.recover_failed_asr_owner(j,o,seconds=.2)
    assert j['state']=='failed' and j['error']=='AccessDenied; cancellation failed' and j['exports']==[]
    assert not m.asr_blocked() and o.closed and c and lease.read_bytes()==before
    proof=json.loads(next(j['folder'].rglob('exit-proof.json')).read_text())
    assert proof['cancel_requested'] is False and proof['cancel_request_observed'] is True
    assert j['asr_failed_recovery_attempts'][o.attempt_id]==j['asr_exit_proof_sha256']

def test_refused_tool_does_not_become_cancelled_even_if_scope_is_already_empty(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'asr_shutdown_requested',threading.Event())
    o.tool_failed=True
    monkeypatch.setattr(m,'terminate_owned',lambda *a,**k:True)
    assert not m.stop_owned(j,p,tree=True)
    assert j['state']=='cancelling' and not c
    j.update(state='failed',stage='failed',error=m.asr_cancel_error(p));m.save(j)
    assert m.recover_failed_asr_owner(j,o,seconds=.1)
    assert j['state']=='failed' and '终止请求失败' in j['error'] and not m.asr_blocked()

@pytest.mark.parametrize('fault',['attempt','job_registry','observer_registry','process','closed','no_job','root_identity','query','job_query','live_member'])
def test_unknown_or_replaced_owner_never_releases(tmp_path,monkeypatch,fault):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch)
    if fault=='attempt':j['asr_attempt_id']='b'*32
    elif fault=='job_registry':m.jobs[j['id']]=dict(j)
    elif fault=='observer_registry':m.unconfirmed_asr[j['id']]=object()
    elif fault=='process':j['process']=object()
    elif fault=='closed':o.closed=True
    elif fault=='no_job':del p.scope
    elif fault=='root_identity':s.root_creation=99
    elif fault=='query':q.denied=True
    elif fault=='job_query':s.denied=True
    elif fault=='live_member':s.active=1
    assert not m.recover_failed_asr_owner(j,o,seconds=.01)
    assert m.asr_blocked() and not c and not list(j['folder'].rglob('exit-proof.json'))
    assert j['state']=='failed'

def test_deadline_cannot_be_renewed_and_shutdown_wakes_wait(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    began=time.monotonic()
    assert not m.recover_failed_asr_owner(j,o,seconds=.02)
    s.active=0
    assert not m.recover_failed_asr_owner(j,o,seconds=30)
    assert time.monotonic()-began<.5 and m.asr_blocked() and not c

def test_unsaved_failed_outcome_cannot_release_a_durable_running_attempt(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'asr_shutdown_requested',threading.Event())
    j.update(state='failed',stage='failed',error='unsaved failure');o.cancel_started=True
    m.retain_unconfirmed_asr(j,o)
    assert not m.recover_failed_asr_owner(j,o,seconds=0)
    assert m.asr_blocked() and not c
    with m.db() as con:public=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
    assert public['state']=='cancelling' and public['asr_exit_guard_pending']

def test_generation_changed_during_window_stops_without_releasing_old_gate(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    result=[]
    thread=threading.Thread(target=lambda:result.append(m.recover_failed_asr_owner(j,o,seconds=.5)))
    thread.start();time.sleep(.02)
    with j['lock']:
        with m.asr_gate_lock:j['asr_attempt_id']='b'*32;s.active=0
    thread.join(1)
    assert not thread.is_alive() and result==[False] and m.asr_blocked() and not c

def test_requested_window_is_capped_without_a_background_retry(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    monkeypatch.setattr(m,'ASR_FAILED_RECOVERY_SECONDS',.02)
    started=time.monotonic()
    assert not m.recover_failed_asr_owner(j,o,seconds=999)
    assert time.monotonic()-started<.5 and o.failed_recovery_expired and m.asr_blocked()

def test_shutdown_interrupts_and_only_allows_one_explicit_nonwaiting_check(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    timer=threading.Timer(.02,m.asr_shutdown_requested.set);timer.start()
    began=time.monotonic()
    try:assert not m.recover_failed_asr_owner(j,o,seconds=30)
    finally:timer.join()
    assert time.monotonic()-began<.5 and m.asr_blocked() and not o.closed
    s.active=0
    assert m.recover_failed_asr_owner(j,o,seconds=0,allow_shutdown=True)
    assert j['state']=='failed' and not m.asr_blocked()

def test_shutdown_during_observe_does_not_expire_the_original_window(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1;observe=o.observe
    def closing_during_observe():
        observe();m.asr_shutdown_requested.set()
    o.observe=closing_during_observe
    assert not m.recover_failed_asr_owner(j,o,seconds=.5)
    assert not getattr(o,'failed_recovery_expired',False)
    s.active=0
    assert m.recover_failed_asr_owner(j,o,seconds=0,allow_shutdown=True)
    assert j['state']=='failed' and not m.asr_blocked()

def test_shutdown_has_only_one_immediate_check_without_extending_deadline(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);s.active=1
    o.failed_recovery_deadline=time.monotonic()+.1;m.asr_shutdown_requested.set()
    assert not m.recover_failed_asr_owner(j,o,seconds=0,allow_shutdown=True)
    s.active=0
    assert not m.recover_failed_asr_owner(j,o,seconds=0,allow_shutdown=True)
    assert not c and m.asr_blocked()

@pytest.mark.parametrize('fault',['proof','db','audit','legacy'])
def test_persistence_failure_keeps_gate_and_failure_until_safe_retry(tmp_path,monkeypatch,fault):
    m,j,p,o,q,s,c=failed(tmp_path,monkeypatch);real=m.atomic_json;realdb=m.db
    def write(path,value):
        if (fault=='proof' and path.name=='exit-proof.json' or value.get('status')=='verified' and
            (fault=='audit' and path.parent.name=='asr-gates' or fault=='legacy' and path.name=='asr-exit-unconfirmed.json')):
            raise OSError('synthetic IO failure')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',write)
    if fault=='db':
        monkeypatch.setattr(m,'db',lambda:(_ for _ in ()).throw(m.sqlite3.OperationalError('synthetic DB failure')))
    assert not m.recover_failed_asr_owner(j,o,seconds=0)
    assert not c and not o.closed and j['state']=='failed' and m.asr_blocked()
    monkeypatch.setattr(m,'atomic_json',real);monkeypatch.setattr(m,'db',realdb)
    # The zero-length window expired: no extension through another helper call.
    assert not m.recover_failed_asr_owner(j,o,seconds=30)
    assert m.release_asr_owner(j,o,cancelled=False,preserve_failed=True)
    assert j['state']=='failed' and j['error']=='AccessDenied; cancellation failed'

@pytest.mark.parametrize('fault',['db','audit'])
def test_old_cancel_proof_stays_immutable_and_failure_survives_retry_restart(tmp_path,monkeypatch,fault):
    m,j,p,o,q,s,c=fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'asr_shutdown_requested',threading.Event())
    real=m.atomic_json;realdb=m.db
    if fault=='db':monkeypatch.setattr(m,'db',lambda:(_ for _ in ()).throw(m.sqlite3.OperationalError('DB fault')))
    else:
        def write(path,value):
            if value.get('status')=='verified':raise OSError('audit fault')
            return real(path,value)
        monkeypatch.setattr(m,'atomic_json',write)
    assert not m.release_asr_owner(j,o,cancelled=True)
    path=next(j['folder'].rglob('exit-proof.json'));before=path.read_bytes()
    monkeypatch.setattr(m,'db',realdb)
    j.update(state='failed',stage='failed',error='original failure');o.cancel_started=True;m.save(j)
    # Fail the audit once more after the recovery DB commit, then restart replay.
    def audit_fail(path,value):
        if value.get('status')=='verified':raise OSError('audit fault')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',audit_fail)
    assert not m.recover_failed_asr_owner(j,o,seconds=0)
    m.save(j);m.jobs.clear();m.unconfirmed_asr.clear()
    monkeypatch.setattr(m,'atomic_json',real);m.reconcile_committed_asr_gates()
    with m.db() as con:public=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
    assert public['state']=='failed' and public['error']=='original failure' and not m.asr_blocked()
    assert before==path.read_bytes() and json.loads(before)['cancel_requested'] is True

def test_failed_save_locks_outcome_even_if_crash_precedes_any_late_recovery(tmp_path,monkeypatch):
    m,j,p,o,q,s,c=fixture(tmp_path,monkeypatch);real=m.atomic_json
    def audit_fail(path,value):
        if value.get('status')=='verified':raise OSError('audit failure')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',audit_fail)
    assert not m.release_asr_owner(j,o,cancelled=True)
    j.update(state='failed',stage='failed',error='refused cancellation');m.save(j)
    m.jobs.clear();m.unconfirmed_asr.clear()
    monkeypatch.setattr(m,'atomic_json',real);m.reconcile_committed_asr_gates()
    with m.db() as con:public=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
    assert public['state']=='failed' and public['error']=='refused cancellation' and not m.asr_blocked()

@pytest.mark.skipif(os.name!='nt',reason='native Windows ownership race')
def test_real_os_child_exits_141ms_after_failed_observation_without_termination(tmp_path,monkeypatch):
    m,j,stub,old,q,s,c=failed(tmp_path,monkeypatch)
    folder=j['folder'];entry=folder/'asr_entry.json';entry.unlink();go=folder/'allow-natural-exit'
    code=('import json,os,sys,time;from pathlib import Path;'
          'Path(sys.argv[1]).write_text(json.dumps({"pid":os.getpid(),"attempt_id":sys.argv[3]}));'
          'deadline=time.monotonic()+4;'
          '\nwhile not Path(sys.argv[2]).exists() and time.monotonic()<deadline:time.sleep(.005)'
          '\ntime.sleep(.141)')
    owner=None
    with (folder/'controlled-child.log').open('wb') as log:
        owner=spawn([sys.executable,'-c',code,str(entry),str(go),j['asr_attempt_id']],external=True,
            process_factory=SuspendedASRProcess,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
            env=os.environ.copy(),
            creationflags=subprocess.CREATE_NO_WINDOW)
        assert not owner.launch_error and owner.scope.assigned
        o=ObservedASR(owner,folder,j['asr_attempt_id']);owner._soundquill_observer=o
        j['process']=owner;m.unconfirmed_asr[j['id']]=o;o.cancel_started=True;o.tool_failed=True
        m.save(j);owner.resume_owned()
        limit=time.monotonic()+2
        while not entry.exists() and time.monotonic()<limit:time.sleep(.005)
        assert entry.exists();o.observe();assert not o.evidence()['tree_complete']
        original=entry.read_bytes();go.touch();began=time.monotonic()
        try:
            assert m.recover_failed_asr_owner(j,o,seconds=2)
            assert .12<=time.monotonic()-began<2
            assert j['state']=='failed' and j['error']=='AccessDenied; cancellation failed'
            assert not m.asr_blocked() and o.closed and entry.read_bytes()==original
            proof=json.loads(next(folder.rglob('exit-proof.json')).read_text())
            assert proof['evidence']['job']['active_processes']==0 and proof['evidence']['tree_complete']
        finally:
            # Bounded read-only natural drain only, never a fallback stop.
            if not o.closed:
                ev=o.wait_observed(5)
                if ev['tree_complete']:o.close();owner.close_owned()
