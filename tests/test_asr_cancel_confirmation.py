"""Cancellation contracts; synthetic identities, no ASR inference or provider."""
import importlib
import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
import pytest
from backend.asr_process_observer import ObservedASR, safe_tool_output

class Query:
    def __init__(self):
        self.parents={11:1,22:11}; self.states={11:self.item(11,100),22:self.item(22,110)}
        self.denied=set(); self.closed=[]; self.snapshot_denied=False
    @staticmethod
    def item(pid,created,exited=False):
        return dict(pid=pid,creation_filetime=created,exit_filetime=200 if exited else 0,
                    wait_result=0 if exited else 258,exit_code=0 if exited else 259)
    def snapshot(self):
        if self.snapshot_denied:raise OSError('synthetic denied')
        return dict(self.parents)
    def open(self,pid):
        if pid in self.denied:raise OSError('synthetic denied')
        return pid
    def state(self,handle):return dict(self.states[handle])
    def close(self,handle):self.closed.append(handle)

def owner(tmp_path):
    query=Query(); process=SimpleNamespace(pid=11,_handle=11,returncode=None)
    attempt='a'*32
    (tmp_path/'asr_entry.json').write_text(json.dumps(dict(pid=22,attempt_id=attempt)))
    observer=ObservedASR(process,tmp_path,attempt,query);observer.observe()
    return process,observer,query

def test_identity_bound_exit_is_observed_not_complete_tree(tmp_path):
    process,observer,q=owner(tmp_path)
    assert observer.worker_pid==22
    q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    evidence=observer.evidence()
    assert evidence['all_observed_exited'] and evidence['worker_identity_bound']
    assert evidence['tree_complete'] is False and evidence['coverage']=='snapshot_best_effort'
    observer.close();observer.close();assert q.closed==[22]

@pytest.mark.parametrize('fault',['parent_reused','child_old','query_denied','snapshot_denied','entry_old'])
def test_identity_failures_never_grant_complete_confirmation(tmp_path,fault):
    p,o,q=owner(tmp_path);o.close()
    q.closed=[];q.states[11]=q.item(11,100)
    o=ObservedASR(p,tmp_path,'a'*32,q)
    if fault=='parent_reused':q.states[11]=q.item(11,120)
    if fault=='child_old':q.states[22]=q.item(22,90)
    if fault=='query_denied':q.denied.add(22)
    if fault=='snapshot_denied':q.snapshot_denied=True
    if fault=='entry_old':(tmp_path/'asr_entry.json').write_text(json.dumps(dict(pid=22,attempt_id='b'*32)))
    o.observe();e=o.evidence()
    assert not e['tree_complete']
    if fault!='entry_old':assert e['issues']

def test_disconnected_grandchild_never_becomes_complete_coverage(tmp_path):
    p,o,q=owner(tmp_path)
    q.parents[44]=33  # Unobserved short-lived intermediate has already exited.
    q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    o.observe()
    assert o.evidence()['all_observed_exited']
    assert not o.evidence()['tree_complete']

def test_safe_output_never_records_unknown_secret(tmp_path):
    assert safe_tool_output(b'ERROR: Access denied\r\n')[:2]==('access_denied','ERROR: Access denied')
    assert safe_tool_output(b'Authorization: Bearer private-secret')[1]==''

@pytest.mark.parametrize('tool_code,exited',[(1,False),(0,False),(1,True),(0,True)])
def test_tree_path_never_falls_back_or_equates_tool_success_with_exit(tmp_path,monkeypatch,tool_code,exited):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    p._soundquill_observer=o;p.poll=lambda: p.returncode
    def forbidden():raise AssertionError('Forbidden fallback termination API')
    p.terminate=p.kill=forbidden
    o.wait_observed=lambda seconds:o.evidence()
    def tool(command,**kwargs):
        assert command==['taskkill','/PID','11','/T','/F']
        assert kwargs['timeout']==15
        if exited:q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
        return SimpleNamespace(returncode=tool_code,stdout=b'',stderr=b'ERROR: Access denied' if tool_code else b'')
    monkeypatch.setattr(module.subprocess,'run',tool)
    assert module.terminate_owned(p,tree=True) is False
    records=[json.loads(line) for line in next(tmp_path.rglob('cancel-process-events.jsonl')).read_text().splitlines()]
    assert records[-1]['all_observed_exited'] is exited
    assert records[-1]['tree_complete'] is False
    assert next(r for r in records if r['event']=='taskkill_returned')['return_code']==tool_code

def test_exited_before_cancel_does_not_execute_tool_or_claim_tree(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    p._soundquill_observer=o;p.poll=lambda:0
    q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    o.wait_observed=lambda seconds:o.evidence()
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:pytest.fail('Exited target must not be terminated'))
    assert module.terminate_owned(p,tree=True) is False
    assert '均已退出' in module.asr_cancel_error(p)

def test_missing_observer_denies_termination_and_confirmation(monkeypatch):
    module=importlib.import_module('backend.app')
    p=SimpleNamespace(pid=11,poll=lambda:None,terminate=lambda:pytest.fail('fallback'))
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:pytest.fail('unverified PID'))
    assert module.terminate_owned(p,tree=True) is False

def test_unconfirmed_gate_survives_memory_reset_and_blocks_resume(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    module.retain_unconfirmed_asr({'id':'owned-test'},o)
    assert module.asr_blocked() and module.unconfirmed_asr['owned-test'] is o
    module.unconfirmed_asr.clear();assert module.asr_blocked()
    monkeypatch.setattr(module,'lookup',lambda identifier:pytest.fail('Must reject before resume side effects'))
    with pytest.raises(module.HTTPException) as error:module.resume_job('another-project')
    assert error.value.status_code==409

def test_normal_exit_cancel_race_uses_confirmation_and_keeps_ownership(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    job={'id':'race','folder':tmp_path,'asr_attempt_id':'a'*32,'lock':threading.RLock(),'cancel_event':threading.Event()}
    p.returncode=0;p._soundquill_observer=o
    def poll():job['cancel_event'].set();return 0
    p.poll=poll
    monkeypatch.setattr(module,'spawn',lambda *a,**k:p)
    monkeypatch.setattr(module,'ObservedASR',lambda *a,**k:o)
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:pytest.fail('Already exited'))
    with pytest.raises(RuntimeError,match='完整进程树退出未确认'):
        module.run_process(job,['synthetic'],'transcribing',persist=lambda job:None)
    assert job['process'] is p and module.asr_blocked() and not o.closed
    assert json.loads((tmp_path/'asr_cancel.json').read_text())['attempt_id']=='a'*32
    last=json.loads((tmp_path/'process-events.jsonl').read_text().splitlines()[-1])
    assert last['event']=='exit_unconfirmed' and last['reason']=='cancel_requested'

def test_global_gate_blocks_another_job_before_config_or_media(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    module.retain_unconfirmed_asr({'id':'old'},o)
    job={'id':'new','folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event()}
    monkeypatch.setattr(module,'runtime_config',lambda:pytest.fail('Blocked job must not read config/start media/model'))
    monkeypatch.setattr(module,'save',lambda job:None)
    module.process_job(job)
    assert job['state']=='failed' and job['exports']==[] and job['error']==module.ASR_BLOCK_MESSAGE

def test_state_failure_keeps_lease_ownership_without_other_termination(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    p.poll=lambda:None;p._soundquill_observer=o
    p.terminate=p.kill=lambda:pytest.fail('Forbidden fallback')
    o.wait_observed=lambda seconds:o.evidence()
    monkeypatch.setattr(module,'ObservedASR',lambda *a,**k:o)
    monkeypatch.setattr(module,'spawn',lambda *a,**k:p)
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout=b'',stderr=b'ERROR: Access denied'))
    job={'id':'save-failure','folder':tmp_path,'asr_attempt_id':'a'*32,'lock':threading.RLock(),'cancel_event':threading.Event()}
    def persist(job):
        if job['stage']=='transcribing':raise OSError('private secret not recorded')
    with pytest.raises(OSError):module.run_process(job,['synthetic'],'transcribing',persist=persist)
    assert job['process'] is p and module.asr_blocked()
    assert json.loads((tmp_path/'asr_cancel.json').read_text())['attempt_id']=='a'*32
    text=(tmp_path/'process-events.jsonl').read_text()+next(tmp_path.rglob('cancel-process-events.jsonl')).read_text()
    assert 'private secret' not in text

def test_lease_and_marker_write_errors_keep_owner_and_durable_restart_gate(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    monkeypatch.setattr(module,'jobs',{})
    p._soundquill_observer=o;p.poll=lambda:None
    p.terminate=p.kill=lambda:pytest.fail('Forbidden fallback')
    o.wait_observed=lambda seconds:o.evidence()
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout=b'',stderr=b'ERROR: Access denied'))
    job={'id':'durable-before-spawn','folder':tmp_path,'asr_attempt_id':'a'*32,'state':'running',
         'asr_exit_guard_pending':True,'lock':threading.RLock(),'cancel_event':threading.Event()}
    module.save(job)  # Pre-spawn guard must succeed before creation.
    monkeypatch.setattr(module,'cancel_attempt',lambda *a:(_ for _ in ()).throw(OSError('private path/key')))
    monkeypatch.setattr(module,'atomic_json',lambda *a:(_ for _ in ()).throw(OSError('private path/key')))
    assert module.stop_owned(job,p,tree=True) is False
    assert o.cancel_started and module.unconfirmed_asr[job['id']] is o
    assert job['asr_gate_marker_write_failed'] and job['asr_cancel_lease_write_failed']
    assert not (tmp_path/'asr-exit-unconfirmed.json').exists()
    module.unconfirmed_asr.clear()  # Simulated restart uses durable SQLite guard.
    assert module.asr_blocked()
    text=next(tmp_path.rglob('cancel-process-events.jsonl')).read_text()
    assert 'private path/key' not in text

def test_unreadable_durable_gate_is_fail_closed(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    monkeypatch.setattr(module,'db',lambda:(_ for _ in ()).throw(OSError('denied')))
    assert module.asr_blocked()

@pytest.mark.parametrize('failure',['late_cancel','second_query_error'])
def test_late_cancel_before_publication_is_failed_and_keeps_owner(tmp_path,monkeypatch,failure):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    monkeypatch.setattr(module,'jobs',{})
    p._soundquill_observer=o;p.poll=lambda:0
    q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    job={'id':'late','folder':tmp_path,'extension':'.wav','provider':'nano','state':'queued',
         'asr_attempt_id':'a'*32,'lock':threading.RLock(),'cancel_event':threading.Event()}
    (tmp_path/'input.wav').write_bytes(b'public fixture')
    monkeypatch.setattr(module,'runtime_config',lambda:{'asr_python':'synthetic'})
    monkeypatch.setattr(module,'runtime_config_path',lambda:tmp_path/'nonsecret')
    monkeypatch.setattr(module,'binary',lambda name:name)
    monkeypatch.setattr(module,'prepare_audio',lambda *a,**k:(tmp_path/'audio.wav',None,{'duration_s':1},True))
    class Proxy:
        def start(self,*a,**k):pass
    monkeypatch.setattr(module,'audio_proxy_service',Proxy())
    def run(job,command,stage,timeout):
        if stage=='probing':
            path=tmp_path/'probe.json';path.write_text(json.dumps({'streams':[{'codec_type':'audio'}]}));return path
        o.attempt_id=job['asr_attempt_id'];job['process']=p;job['process_stage']='transcribing'
        path=Path(command[command.index('--output')+1]);path.write_text(json.dumps({'attempt_id':job['asr_attempt_id'],'chunks':[],'engine':{}}))
    monkeypatch.setattr(module,'run_process',run)
    def normalize(*a):
        assert module.gpu_lock.locked()  # No new worker before terminal decision.
        if failure=='late_cancel':job['cancel_event'].set()
        return {'text':'public','segments':[],'warnings':[]}
    monkeypatch.setattr(module,'normalize',normalize)
    if failure=='second_query_error':
        original_finish=module.finish_asr_owner
        def finish(job,close=True):
            if close:
                q.state=lambda handle:(_ for _ in ()).throw(OSError('synthetic query denial'))
                o.wait_observed=lambda seconds:o.evidence()
            return original_finish(job,close=close)
        monkeypatch.setattr(module,'finish_asr_owner',finish)
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:pytest.fail('Exited target'))
    module.process_job(job)
    assert job['state']=='failed' and job['exports']==[] and module.asr_blocked()
    assert job['process'] is p and not o.closed and not module.gpu_lock.locked()
    if failure=='late_cancel':assert not (tmp_path/'raw.json').exists()

def test_shutdown_marks_all_owners_before_any_lease_error(tmp_path,monkeypatch):
    import asyncio
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    p._soundquill_observer=o
    first={'id':'queued','state':'queued','folder':tmp_path,'asr_attempt_id':'old','process':None,'cancel_event':threading.Event(),'lock':threading.RLock()}
    active={'id':'active','state':'running','folder':tmp_path,'asr_attempt_id':'a'*32,'process':p,'process_stage':'transcribing','cancel_event':threading.Event(),'lock':threading.RLock()}
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    monkeypatch.setattr(module,'jobs',{'queued':first,'active':active});monkeypatch.setattr(module,'summary_runs',{})
    service=SimpleNamespace(recover=lambda:None,shutdown=lambda:None)
    monkeypatch.setattr(module,'analysis_service',service);monkeypatch.setattr(module,'audio_proxy_service',service)
    monkeypatch.setattr(module,'cancel_attempt',lambda *a:(_ for _ in ()).throw(OSError('private shutdown path')))
    processed=[]
    def stop(job,process,tree):
        assert first['cancel_event'].is_set() and active['cancel_event'].is_set() and o.cancel_started
        processed.append(job['id']);return False
    monkeypatch.setattr(module,'stop_owned',stop)
    async def cycle():
        async with module.lifespan(module.app):pass
    asyncio.run(cycle())
    assert processed==['active'] and module.asr_blocked()

def test_observer_constructor_failure_retains_launcher_and_blocks_other_asr(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    job={'id':'constructor-failure','state':'running','folder':tmp_path,'asr_attempt_id':'a'*32,'lock':threading.RLock(),'cancel_event':threading.Event()}
    monkeypatch.setattr(module,'jobs',{job['id']:job})
    monkeypatch.setattr(module,'ObservedASR',lambda *a,**k:(_ for _ in ()).throw(OSError('private environment')))
    monkeypatch.setattr(module,'spawn',lambda *a,**k:p)
    with pytest.raises(RuntimeError,match='身份核验未建立'):
        module.run_process(job,['synthetic'],'transcribing')
    assert job['process'] is p and module.unconfirmed_asr[job['id']] is p
    module.unconfirmed_asr.clear();assert module.asr_blocked()

def test_pending_row_with_only_job_membership_is_not_valid_owner(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    job={'id':'stale-member','state':'failed','asr_exit_guard_pending':True}
    monkeypatch.setattr(module,'jobs',{job['id']:job})
    module.save(job);assert module.asr_blocked()

def test_uncertain_spawn_failure_preserves_durable_pre_spawn_guard(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    job={'id':'uncertain-spawn','state':'running','folder':tmp_path,'asr_attempt_id':'a'*32,'lock':threading.RLock(),'cancel_event':threading.Event()}
    monkeypatch.setattr(module,'jobs',{job['id']:job})
    monkeypatch.setattr(module,'spawn',lambda *a,**k:(_ for _ in ()).throw(OSError('synthetic spawn boundary failure')))
    with pytest.raises(OSError):module.run_process(job,['synthetic'],'transcribing')
    assert job['asr_exit_guard_pending'] is True and module.asr_blocked()
    module.jobs.clear();assert module.asr_blocked()

def test_normal_completion_cannot_close_still_alive_observed_worker(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'unconfirmed_asr',{})
    p._soundquill_observer=o;p.poll=lambda:0
    q.states[11]=q.item(11,100,True)
    o.wait_observed=lambda seconds:o.evidence()
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:pytest.fail('Exited launcher must not be terminated'))
    job={'id':'normal-live-worker','folder':tmp_path,'asr_attempt_id':'a'*32,'process':p}
    assert module.finish_asr_owner(job) is False
    assert not o.closed and job['process'] is p and module.asr_blocked()

def test_normal_completed_observed_set_can_release_without_tree_success_claim(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app');p,o,q=owner(tmp_path)
    p._soundquill_observer=o;q.states[11]=q.item(11,100,True);q.states[22]=q.item(22,110,True)
    job={'process':p,'process_stage':'transcribing','asr_exit_guard_pending':True}
    assert module.finish_asr_owner(job,close=False) is True and not o.closed
    assert o.evidence()['tree_complete'] is False
    assert module.finish_asr_owner(job) is True and o.closed and job['process'] is None
    assert job['asr_exit_guard_pending'] is False
