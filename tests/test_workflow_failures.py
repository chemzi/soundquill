"""Synthetic only: failures stay failures, completed openings stay readable."""
import copy,json,threading
import pytest
from backend.providers import AnalysisAPIError
from backend.long_analysis import AnalysisPlan,ReportBudgetExceeded,size
from backend.workflow_errors import failure_details
from backend.incremental_transcript import digest
from test_analysis_workflow import workflow,settled,value
from test_analysis import analysis

def test_received_valid_json_above_advisory_target_is_retained_before_merge_preflight():
    source={'duration':20,'segments':[{'text':'合成文字。'*1200,'start':0,'end':20}]}
    plan=AnalysisPlan(source,'分析',{'body':'核对','version':1},[],13000,max_output_tokens=None,max_output_bytes=65540)
    assert len(plan.chunks)==2
    class Received:
        calls=0
        def generate_stream(self,messages,cancel,delta):
            self.calls+=1;output={'points':[],'uncertainty':'字'*2200};delta(json.dumps(output));return output
    provider=Received();checkpoints=[]
    from backend.long_analysis import AnalysisPreflightError
    with pytest.raises(AnalysisPreflightError) as error:plan.execute(provider,threading.Event(),lambda *a,**k:None,lambda *a:None,checkpoints.append)
    details=failure_details(error.value)
    assert provider.calls==2 and len(checkpoints)==2
    assert details['error_code']=='request_input_limit' and details['failure_stage']=='request_preflight'
    assert details['request_actual_bytes']>details['request_limit_bytes']==13000
    assert details['failure_call_index']==3 and plan.coverage['max_output_tokens_per_call'] is None
    partial=error.value.partial_result
    assert partial['completed_source_chunks']==2 and partial['complete'] is False
    assert [r['uncertainty'] for r in partial['verified_reports']]==['字'*2200]*2
    assert plan.coverage['report_budget_policy']=='advisory-target'

@pytest.mark.parametrize('status,code',[(400,'http_error'),(429,'rate_limit'),(200,'inconsistent_stream')])
def test_failed_phase_preserves_safe_metadata_not_exception_text(workflow,monkeypatch,status,code):
    w,_,jid,_,calls,payload,complete,*_=workflow;complete('合成资料。')
    factory=w.analysis.provider_factory
    class Failure:
        def __init__(self):self.fingerprint=factory().fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,*args):raise AnalysisAPIError('DO-NOT-ECHO-RAW-PRIVATE-RESPONSE',code,True,2,http_status=status)
    monkeypatch.setattr(w.analysis,'provider_factory',Failure)
    w.arm(jid,payload());settled(w,jid);doc=w.load(jid);entry=doc['phases']['full']
    assert doc['state']=='completed_with_failure' and entry['state']=='failed' and entry['http_status']==status
    assert entry['retry_after_s']==2 and entry['error_code']==code and entry['failure_stage']=='provider_response'
    assert doc['phases']['correction']['state']=='skipped' and 'DO-NOT-ECHO' not in json.dumps(doc)

@pytest.mark.parametrize('phase',['full','correction'])
def test_worker_start_failure_finishes_workflow_without_provider_call(workflow,monkeypatch,phase):
    w,_,jid,_,calls,payload,complete,*_=workflow;complete('合成资料。')
    original_start=threading.Thread.start
    def start(thread):
        if getattr(thread,'_target',None)==w._execute:raise RuntimeError('private')
        return original_start(thread)
    if phase=='full':
        monkeypatch.setattr(threading.Thread,'start',start)
        w.arm(jid,payload())
    else:
        w.arm(jid,payload());settled(w,jid);doc=w.load(jid);doc['state']='armed';w.save(doc)
        monkeypatch.setattr(threading.Thread,'start',start)
        w._reserve(doc,'correction',{'transcript':doc['phases']['full']['source_snapshot'],'revision':doc['phases']['full']['input_revision']})
    doc=w.load(jid);assert doc['state']=='completed_with_failure'
    assert doc['phases'][phase]['error_code']=='worker_start_failed' and doc['phases'][phase]['failure_stage']=='worker_start'
    assert calls==([] if phase=='full' else ['full']) and not w.runs

def test_completed_opening_survives_full_and_full_failure(workflow,monkeypatch):
    w,module,jid,current,calls,payload,complete,*_=workflow
    current[0]=value('甲'*1000+'。');w.arm(jid,payload());settled(w,jid,'opening')
    saved=w.load(jid)['phases']['opening']['result'];factory=w.analysis.provider_factory
    class Failure:
        def __init__(self):self.fingerprint=factory().fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,*args):raise ValueError('not for rendering')
    monkeypatch.setattr(w.analysis,'provider_factory',Failure)
    final=copy.deepcopy(current[0]['transcript']);final['duration']=40;final['text']+='尾部。'
    final['segments'].append({'text':'尾部。','start':20.,'end':40.})
    complete(final['text']);current[0].update(transcript=final,segments=final['segments'],revision=digest(final))
    job=module.lookup(jid);job['transcript']=final;module.save(job)
    w.tick(jid);settled(w,jid)
    doc=w.read(jid);assert doc['state']=='completed_with_failure' and doc['phases']['opening']['state']=='completed'
    assert doc['phases']['opening']['result']==saved and doc['phases']['full']['result'] is None

@pytest.mark.parametrize('invalid',[None,'wrong_attempt','wrong_scope','unvalidated','compact','bad_quote','changed_source','missing_current','none_snapshot'])
def test_old_opening_restored_only_from_bound_event_without_db_write(workflow,invalid):
    w,module,jid,current,calls,payload,_,*_=workflow
    current[0]=value('甲'*1000+'。');w.arm(jid,payload());settled(w,jid,'opening')
    doc=w.load(jid);opening=doc['phases']['opening'];saved=copy.deepcopy(opening['result']);source=copy.deepcopy(opening['source_snapshot'])
    final=copy.deepcopy(source);final['duration']=40;final['segments'].append({'text':'尾段。','start':20,'end':40});final['text']+='尾段。'
    job=module.lookup(jid);job.update(state='completed',transcript=final);module.save(job)
    current[0]=dict(value('unused',complete=True),transcript=final,revision=digest({'attempt':doc['attempt_id'],'transcript':final}))
    opening.update(state='superseded',result=None);doc['state']='completed_with_failure';doc['phases']['full'].update(state='failed',reserved=True);w.save(doc)
    with w.db() as con:
        row=con.execute("SELECT seq,document FROM workflow_events WHERE job=? AND json_extract(document,'$.type')='analysis_completed'",(jid,)).fetchone();event=json.loads(row[1])
        if invalid=='wrong_attempt':event['attempt_id']='other'
        elif invalid=='wrong_scope':event['result']['analysis_scope']='full'
        elif invalid=='unvalidated':event['validated']=False
        elif invalid=='compact':event.pop('result');event['document_ref']=True
        elif invalid=='bad_quote':event['result']['points'][0]['citations'][0]['quote']='不存在的原文'
        elif invalid=='changed_source':current[0]['transcript']['segments'][0]['text']='变更后的来源'
        elif invalid=='missing_current':current[0]['transcript']=None
        elif invalid=='none_snapshot':current[0]=None
        con.execute('UPDATE workflow_events SET document=? WHERE job=? AND seq=?',(json.dumps(event),jid,row[0]))
        before=con.execute('SELECT document FROM analysis_workflows WHERE job=?',(jid,)).fetchone()[0]
    result=w.read(jid)
    with w.db() as con:assert con.execute('SELECT document FROM analysis_workflows WHERE job=?',(jid,)).fetchone()[0]==before
    assert result['phases']['opening']['state']=='superseded' and result['phases']['full']['state']=='failed'
    if invalid is None:assert result['phases']['opening']['saved_result_verified'] and result['phases']['opening']['saved_result']==saved
    else:assert not result['phases']['opening'].get('saved_result_verified')
    assert calls==['opening']

def test_unknown_error_fields_never_echo_private_strings():
    error=RuntimeError('PRIVATE');error.code='PRIVATE';error.failure_stage='PRIVATE';error.http_status='PRIVATE'
    assert 'PRIVATE' not in json.dumps(failure_details(error))
