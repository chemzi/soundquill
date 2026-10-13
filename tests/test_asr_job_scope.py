"""Job scope, durable recovery and native launch boundaries; no model calls."""
import importlib,json,subprocess,threading
from types import SimpleNamespace
import pytest
from backend.asr_process_observer import ObservedASR
from backend.windows_asr_job import SuspendedASRProcess
from backend.windows_asr_job import OwnershipUnavailable

class Query:
    def __init__(self):self.exited=False;self.denied=False
    def state(self,handle):
        if self.denied:raise OSError('query denied')
        return {'pid':handle,'creation_filetime':100 if handle==11 else 110,
                'exit_filetime':200 if self.exited else 0,'wait_result':0 if self.exited else 258,
                'exit_code':0 if self.exited else 259}
    def snapshot(self):return {11:1,22:11}
    def open(self,pid):return pid
    def close(self,handle):pass

class Scope:
    assigned=True;root_creation=None;active=0;total=2;denied=False
    def query(self):
        if self.denied:raise OSError('query denied')
        return {'active_processes':self.active,'total_processes':self.total,'limit_flags':0,
                'assigned_before_resume':self.assigned,'no_breakaway_or_kill_on_close':True}

def fixture(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');data=tmp_path/'db';data.mkdir()
    monkeypatch.setattr(module,'DATA',data);monkeypatch.setattr(module,'jobs',{})
    monkeypatch.setattr(module,'unconfirmed_asr',{})
    folder=tmp_path/'jobs'/'owned';folder.mkdir(parents=True)
    attempt='a'*32
    (folder/'asr_entry.json').write_text(json.dumps({'pid':22,'attempt_id':attempt}))
    scope=Scope();q=Query();closed=[]
    p=SimpleNamespace(pid=11,_handle=11,scope=scope,returncode=0,created_suspended=True,
        resume_requested=True,resumed=True,poll=lambda:0,close_owned=lambda:closed.append(True))
    p.terminate=p.kill=lambda:pytest.fail('No alternate ASR termination')
    o=ObservedASR(p,folder,attempt,q);p._soundquill_observer=o;o.observe();q.exited=True
    job={'id':'owned','state':'cancelling','stage':'cancelling','folder':folder,'storage_root':str(folder.parent),
         'asr_attempt_id':attempt,'asr_exit_guard_pending':True,'process':p,'exports':[],
         'cancel_event':threading.Event(),'lock':threading.RLock()}
    job['cancel_event'].set();module.jobs[job['id']]=job;module.save(job)
    return module,job,p,o,q,scope,closed

def test_verified_cancel_releases_only_own_attempt_and_retains_audit(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    assert m.stop_owned(j,p,tree=True)
    assert j['state']=='cancelled' and j['process'] is None and o.closed and closed
    assert not m.asr_blocked()
    assert (j['folder']/'asr_cancel.json').exists()
    assert json.loads((m.DATA/'asr-exit-unconfirmed.json').read_text())['status']=='verified'
    assert (j['folder']/'asr-attempts'/o.attempt_id/'exit-proof.json').exists()
    m.unconfirmed_asr.clear();m.jobs.clear();assert not m.asr_blocked()
    assert m.release_asr_owner(j,o,cancelled=True)  # Same identity is idempotent.
    saved_id=j['id'];j['id']='other'
    assert not m.stop_owned(j,p,tree=True)
    j['id']=saved_id
    j['asr_attempt_id']='b'*32
    assert not m.release_asr_owner(j,o,cancelled=True)
    assert not m.stop_owned(j,p,tree=True)

def test_root_exited_with_live_grandchild_cannot_release_or_close(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);s.active=1
    assert o.evidence()['all_observed_exited'] and not o.evidence()['tree_complete']
    assert not m.release_asr_owner(j,o,cancelled=True) and not closed

@pytest.mark.parametrize('fault',['proof','audit','legacy'])
def test_partial_write_failure_blocks_then_retries_without_deleting_proof(tmp_path,monkeypatch,fault):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    m.retain_unconfirmed_asr(j,o);real=m.atomic_json
    def fail(path,value):
        if (fault=='proof' and path.name=='exit-proof.json') or (value.get('status')=='verified' and
            ((fault=='audit' and path.parent.name=='asr-gates') or (fault=='legacy' and path.name=='asr-exit-unconfirmed.json'))):
            raise OSError('private error must not be recorded')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',fail)
    assert not m.release_asr_owner(j,o,cancelled=True)
    j.update(state='failed',stage='failed');m.save(j)  # Real outer error handling.
    assert not closed and not o.closed and j['process'] is p and m.asr_blocked()
    proof=j['folder']/'asr-attempts'/o.attempt_id/'exit-proof.json'
    before=proof.read_bytes() if proof.exists() else None
    m.unconfirmed_asr.clear();assert m.asr_blocked()
    monkeypatch.setattr(m,'atomic_json',real)
    assert m.release_asr_owner(j,o,cancelled=True)
    assert not m.asr_blocked()
    if before is not None:assert proof.read_bytes()==before

def test_committed_proof_recovers_audit_on_restart_but_old_unknown_stays_blocked(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);real=m.atomic_json
    m.retain_unconfirmed_asr(j,o)
    def fail(path,value):
        if value.get('status')=='verified':raise OSError('write fault')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',fail)
    assert not m.release_asr_owner(j,o,cancelled=True)
    j.update(state='failed',stage='failed');m.save(j)
    m.unconfirmed_asr.clear();m.jobs.clear()
    monkeypatch.setattr(m,'atomic_json',real)
    m.reconcile_committed_asr_gates();assert not m.asr_blocked()
    with m.db() as con:
        public=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
        assert not public['asr_exit_guard_pending'] and not public['asr_exit_unconfirmed']
        assert public['state']=='cancelled'
    unknown=m.DATA/'asr-gates'/('b'*32+'.json')
    real(unknown,{'status':'pending','attempt_id':'b'*32,'job_id':'lost'})
    m.reconcile_committed_asr_gates();assert m.asr_blocked()
    assert unknown.exists() and json.loads(unknown.read_text())['status']=='pending'

def test_corrupt_legacy_marker_is_never_replaced_by_new_attempt(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    legacy=m.DATA/'asr-exit-unconfirmed.json';legacy.write_bytes(b'corrupt old evidence')
    m.retain_unconfirmed_asr(j,o)
    assert legacy.read_bytes()==b'corrupt old evidence'
    assert m.release_asr_owner(j,o,cancelled=True)
    assert legacy.read_bytes()==b'corrupt old evidence' and m.asr_blocked()

def test_wrong_durable_attempt_cannot_release_another_guard(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    with m.db() as con:
        value=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0]);value['asr_attempt_id']='b'*32
        con.execute('UPDATE jobs SET metadata=?',(json.dumps(value),))
    assert not m.release_asr_owner(j,o,cancelled=True)
    assert m.asr_blocked() and not closed

def test_empty_job_cannot_hide_retained_handle_query_failure(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);q.denied=True
    assert not o.evidence()['tree_complete'] and not m.release_asr_owner(j,o) and not closed

@pytest.mark.parametrize('resume_requested',[False,True])
def test_unassigned_suspended_root_only_proves_no_execution_when_never_resumed(tmp_path,monkeypatch,resume_requested):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    o.objects.pop(22);o.worker_pid=None;s.assigned=False;s.total=0
    p.resume_requested=resume_requested;p.resumed=False
    assert o.evidence()['tree_complete'] is (not resume_requested)
    if not resume_requested:assert m.release_asr_owner(j,o,cancelled=True)

def test_tool_success_with_job_member_still_alive_is_not_cancel_success(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);q.exited=False;s.active=1
    o.wait_observed=lambda seconds:o.evidence()
    def tool(*args,**kwargs):
        q.exited=True
        return SimpleNamespace(returncode=0,stdout=b'',stderr=b'')
    monkeypatch.setattr(m.subprocess,'run',tool)
    assert not m.stop_owned(j,p,tree=True) and m.asr_blocked() and not closed

def test_restore_failure_returns_original_suspended_owner_without_resume(tmp_path,monkeypatch):
    boundary=importlib.import_module('backend.external_process');order=[]
    p=SuspendedASRProcess.__new__(SuspendedASRProcess)
    p.launch_error=None;p.launch_winerror=None;p.launch_errors=[];p.resume_requested=False
    p.mark_launch_error('job_assignment_failed',5)
    p.terminate=p.kill=lambda:pytest.fail('No fallback')
    monkeypatch.setattr(boundary,'_windows_frozen',lambda:True)
    monkeypatch.setattr(boundary,'_get_directory',lambda:'original')
    def set_directory(value):
        order.append('restore' if value else 'clear')
        if value:raise OSError('restore failed')
    monkeypatch.setattr(boundary,'_set_directory',set_directory)
    def factory(*a,**k):order.append('factory');return p
    assert boundary.spawn(['synthetic'],external=True,process_factory=factory) is p
    assert order==['clear','factory','restore'] and not p.resume_requested
    assert p.launch_error=='job_assignment_failed' and p.launch_winerror==5
    assert p.launch_errors[-1]['category']=='dll_restore_failed'

def test_native_close_refuses_nonempty_group_even_when_root_exited():
    p=SuspendedASRProcess.__new__(SuspendedASRProcess)
    p.poll=lambda:0;p.scope=Scope();p.scope.active=1
    p.created_suspended=True;p.resume_requested=True;p.resumed=True
    with pytest.raises(OSError,match='owned_group_exit_unconfirmed'):p.close_owned()

@pytest.mark.parametrize('previous',[0,2,0xffffffff])
def test_uncertain_resume_is_never_retried(previous):
    p=SuspendedASRProcess.__new__(SuspendedASRProcess);calls=[]
    p.scope=Scope();p.scope.api=SimpleNamespace(ResumeThread=lambda h:calls.append(h) or previous)
    p._thread=12;p.launch_error=None;p.launch_winerror=None;p.launch_errors=[]
    p.resume_requested=False;p.resumed=False
    with pytest.raises(OSError,match='resume_unconfirmed'):p.resume_owned()
    with pytest.raises(OSError,match='owned_launch_not_ready'):p.resume_owned()
    assert calls==[12] and p.resume_requested and not p.resumed

def test_post_create_assign_exception_returns_suspended_owner(tmp_path,monkeypatch):
    import os,_winapi
    native=importlib.import_module('backend.windows_asr_job')
    class BrokenScope(Scope):
        def assign(self,handle):raise RuntimeError('unexpected post-create failure')
        def close(self):pytest.fail('Existing owner cannot be discarded')
    monkeypatch.setattr(native,'JobScope',BrokenScope)
    monkeypatch.setattr(_winapi,'CreateProcess',lambda *a:(101,102,11,12))
    with (tmp_path/'out.log').open('wb') as log:
        p=SuspendedASRProcess(['synthetic'],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,env=os.environ.copy())
    assert p._handle==101 and p._thread==102 and not p.resume_requested
    assert p.launch_error=='job_assignment_failed'

def test_sql_failure_after_proof_requires_successful_transaction_before_release(tmp_path,monkeypatch):
    import sqlite3
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);real_db=m.db
    class FaultConnection:
        def __init__(self):self.con=real_db()
        def __enter__(self):return self
        def __exit__(self,*args):return self.con.__exit__(*args)
        def execute(self,sql,*args):
            if sql.startswith('UPDATE jobs'):raise sqlite3.OperationalError('write fault')
            return self.con.execute(sql,*args)
    monkeypatch.setattr(m,'db',FaultConnection)
    assert not m.release_asr_owner(j,o,cancelled=True) and m.asr_blocked() and not closed
    assert (j['folder']/'asr-attempts'/o.attempt_id/'exit-proof.json').exists()
    monkeypatch.setattr(m,'db',real_db)
    assert m.release_asr_owner(j,o,cancelled=True) and not m.asr_blocked()

def test_dll_restore_failure_does_not_erase_proven_no_child(monkeypatch):
    boundary=importlib.import_module('backend.external_process')
    monkeypatch.setattr(boundary,'_windows_frozen',lambda:True)
    monkeypatch.setattr(boundary,'_get_directory',lambda:'original')
    def restore(value):
        if value:raise OSError('restore failed')
    monkeypatch.setattr(boundary,'_set_directory',restore)
    def factory(*a,**k):raise OwnershipUnavailable(5,'process_create_failed')
    with pytest.raises(OwnershipUnavailable) as error:boundary.spawn(['synthetic'],external=True,process_factory=factory)
    assert error.value.no_child_created

def test_timeout_then_late_cancel_and_audit_failure_stays_failed_after_restart(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);real=m.atomic_json
    j.update(state='running',stage='transcribing');m.save(j)
    # cancel_event is already true, but the watchdog has adjudicated timeout.
    def fail(path,value):
        if value.get('status')=='verified':raise OSError('audit fault')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',fail)
    assert not m.stop_owned(j,p,tree=True,cancelled=False)
    j.update(state='failed',stage='failed',error='ASR阶段持续无进展');m.save(j)
    proof=j['folder']/'asr-attempts'/o.attempt_id/'exit-proof.json'
    assert json.loads(proof.read_text())['cancel_requested'] is False
    monkeypatch.setattr(m,'atomic_json',real)
    m.unconfirmed_asr.clear();m.jobs.clear();m.reconcile_committed_asr_gates()
    assert not m.asr_blocked()
    with m.db() as con:public=json.loads(con.execute('SELECT metadata FROM jobs').fetchone()[0])
    assert public['state']=='failed' and public['error']=='ASR阶段持续无进展'

def test_retry_cannot_replace_an_immutable_timeout_outcome_with_late_cancel(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch);real=m.atomic_json
    def fail(path,value):
        if value.get('status')=='verified':raise OSError('audit fault')
        return real(path,value)
    monkeypatch.setattr(m,'atomic_json',fail)
    assert not m.release_asr_owner(j,o,cancelled=False)
    j.update(state='failed',stage='failed',error='timeout');m.save(j)
    monkeypatch.setattr(m,'atomic_json',real)
    assert m.release_asr_owner(j,o,cancelled=True)
    assert j['state']=='failed' and j['error']=='timeout' and not m.asr_blocked()

def test_normal_launcher_exit_waits_for_job_drain_before_any_cancel_or_publication(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    j['cancel_event'].clear();j.update(state='running',stage='transcribing');m.save(j);s.active=1
    calls=[]
    def drain(seconds):
        calls.append(seconds);assert not o.cancel_started
        assert not (j['folder']/'asr_cancel.json').exists()
        s.active=0;return o.evidence()
    o.wait_observed=drain
    assert m.finish_asr_owner(j,close=False) and calls==[2]
    assert not closed and j['process'] is p and not o.cancel_started
    j.update(state='completed',stage='completed')
    assert m.finish_asr_owner(j) and not m.asr_blocked() and closed
    assert not (j['folder']/'asr_cancel.json').exists()

def test_normal_drain_deadline_then_proved_stop_is_failed_with_unblocked_message(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    j['cancel_event'].clear();j.update(state='running',stage='transcribing');m.save(j);s.active=1
    def wait(seconds):
        if o.cancel_started:s.active=0
        return o.evidence()
    o.wait_observed=wait
    assert not m.finish_asr_owner(j,close=False)
    assert '结果未发布' in j['asr_finish_error'] and '已确认退出' in j['asr_finish_error']
    assert j['process'] is None and not m.asr_blocked()
    assert j['state']!='completed' and not json.loads(next(j['folder'].rglob('exit-proof.json')).read_text())['cancel_requested']

def test_normal_drain_deadline_with_live_member_preserves_guard(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    j['cancel_event'].clear();j.update(state='running',stage='transcribing');m.save(j);s.active=1
    o.wait_observed=lambda seconds:o.evidence()
    assert not m.finish_asr_owner(j,close=False)
    assert m.asr_blocked() and not closed and j['process'] is p
    assert '退出未确认' in j['asr_finish_error']

def test_proved_exit_with_failed_durable_release_reports_commit_failure(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'atomic_json',lambda *a:(_ for _ in ()).throw(OSError('write fault')))
    assert not m.stop_owned(j,p,tree=True)
    message=m.asr_cancel_error(p)
    assert '已确认退出' in message and '门禁的提交未完成' in message
    assert '完整进程树退出未确认' not in message and m.asr_blocked()

def test_new_attempt_clears_stale_normal_finish_message_before_launch(tmp_path,monkeypatch):
    m,j,p,o,q,s,closed=fixture(tmp_path,monkeypatch)
    j['cancel_event'].clear();j['asr_finish_error']='old attempt may continue'
    del p.scope  # Legacy stub: no native creation or Resume is executed.
    monkeypatch.setattr(m,'spawn',lambda *a,**k:p)
    monkeypatch.setattr(m,'ObservedASR',lambda *a,**k:o)
    m.run_process(j,['synthetic'],'transcribing',persist=m.save)
    assert 'asr_finish_error' not in j
