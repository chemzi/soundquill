"""Deterministic stable-text and opt-in workflow tests; mock providers only."""
import copy,json,threading,time,uuid
from concurrent.futures import ThreadPoolExecutor
import pytest,httpx
from fastapi import HTTPException
from backend.analysis_workflow import AnalysisWorkflow
from backend.incremental_transcript import character_count,opening_snapshot,digest,snapshot
from backend.correction_proposals import validate_proposals,overlay
from backend.asr_checkpoint import ChunkStore,atomic_json
from backend.asr_worker import REVIEWED_ALIGNMENT
from test_analysis import analysis

def transcript(text):return {'duration':20,'text':text,'segments':[{'text':text,'start':0.,'end':20.}]}
def value(text,attempt='a'*32,complete=False,stable=True):
    t=transcript(text)
    return {'mode':'completed-chunk-incremental','native_streaming':False,'attempt_id':attempt,'complete':complete,'stable':stable,
        'stable_char_count':character_count(text),'segments':t['segments'],'transcript':t,'revision':digest({'attempt':attempt,'transcript':t})}

@pytest.fixture
def workflow(analysis,monkeypatch):
    module,service,client,ids,*_=analysis;identifier=ids[0]
    assert client.post('/api/settings/analysis',json={'base_url':'https://example.invalid/v1','model':'workflow-mock','api_key':'SYNTHETIC-WORKFLOW-CREDENTIAL','allow_text_upload':True}).status_code==200
    calls=[];release=threading.Event();release.set();entered=threading.Event();fail_opening=[False];late_ignore_cancel=[False]
    fingerprint=service.configuration()['destination_fingerprint']
    class Provider:
        model='workflow-mock';requires_text_consent=True
        def __init__(self):self.fingerprint=fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,on_delta):
            payload=json.loads(messages[1]['content']);sources=payload['sources']
            phase='correction' if 'suggestions' in messages[0]['content'] else 'opening' if payload['question'].startswith('开篇初判：') else 'full'
            calls.append(phase)
            if phase=='opening':
                entered.set()
                while not release.wait(.01):
                    if cancel.is_set() and not late_ignore_cancel[0]:raise InterruptedError()
                if fail_opening[0]:raise ValueError('controlled failure')
            if cancel.is_set() and not late_ignore_cancel[0]:raise InterruptedError()
            if phase=='correction':return {'suggestions':[]}
            source=sources[0];on_delta('{"points":')
            return {'points':[{'claim':'模拟结论','citations':[{'segment_id':source['id'],'quote':source['text'][:3]}]}],'uncertainty':''}
    monkeypatch.setattr(service,'provider_factory',Provider)
    item=module.lookup(identifier);item.update(state='running',asr_attempt_id='a'*32);module.save(item)
    current=[value('甲'*998+'。')]
    w=AnalysisWorkflow(lambda:module.DATA,module.lookup,module.project_folder,service,watch=False)
    w.snapshot_reader=lambda j:copy.deepcopy(current[0])
    payload=lambda **extras:{'request_id':uuid.uuid4().hex,'attempt_id':module.lookup(identifier).get('asr_attempt_id'),'destination_fingerprint':fingerprint,'allow_text_upload':True,**extras}
    def complete(text):
        current[0]=value(text,attempt=module.lookup(identifier)['asr_attempt_id'],complete=True)
        item=module.lookup(identifier);item.update(state='completed',transcript=current[0]['transcript']);module.save(item)
    try:yield w,module,identifier,current,calls,payload,complete,release,entered,fail_opening,late_ignore_cancel
    finally:release.set();w.shutdown()

def settled(w,identifier,phase='full'):
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        d=w.read(identifier)
        if d['phases'][phase]['state'] in ('completed','failed','cancelled','superseded','skipped','interrupted'):return d
        time.sleep(.01)
    pytest.fail('mock workflow did not settle')

def test_source_attempt_changes_while_queued_at_http_gate_never_send(workflow,monkeypatch):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    config={**w.analysis.configuration(),'reader_concurrency':1,'adaptive_concurrency':False}
    monkeypatch.setattr(w.analysis,'configuration',lambda:dict(config))
    gate=w.analysis.request_gate;gate.configure(1,False);complete('甲'*1100+'。')
    with gate.lease(threading.Event()):
        w.arm(identifier,payload());run=w.runs[(identifier,'full')]
        deadline=time.monotonic()+2
        while not gate.snapshot()['waiting'] and time.monotonic()<deadline:time.sleep(.01)
        assert gate.snapshot()['waiting']==1 and calls==[]
        item=module.lookup(identifier);item['asr_attempt_id']='b'*32;module.save(item)
    run['thread'].join(2)
    assert not run['thread'].is_alive() and calls==[]
    assert w.load(identifier)['state']=='superseded'

def test_999_no_opening_1000_complete_boundary_once_despite_duplicate_events(workflow):
    w,_,identifier,current,calls,payload,*_=workflow;intent=payload();w.arm(identifier,intent)
    assert current[0]['stable_char_count']==999 and calls==[]
    current[0]=value('甲'*999+'。')
    with ThreadPoolExecutor(4) as pool:list(pool.map(lambda _:w.tick(identifier),range(12)))
    settled(w,identifier,'opening');assert calls==['opening']
    w.arm(identifier,intent);w.tick(identifier);assert calls==['opening']

def test_unstable_revisions_do_not_count_and_stable_source_boundary_can_trigger_opening(workflow):
    w,_,identifier,current,calls,payload,*_=workflow;w.arm(identifier,payload())
    current[0]=value('甲'*1000,stable=False);w.tick(identifier);assert not calls
    current[0]=value('甲'*1000);w.tick(identifier);settled(w,identifier,'opening')
    source=w.load(identifier)['phases']['opening']['source_snapshot']['text'];assert source=='甲'*1000 and calls==['opening']
    assert character_count('甲 \t\n💡　乙')==3

@pytest.mark.parametrize('length',[998,999,1000,1100])
def test_end_has_priority_and_short_tasks_only_get_full(workflow,length):
    w,_,identifier,current,calls,payload,complete,*_=workflow;complete('甲'*length+'。')
    w.arm(identifier,payload());settled(w,identifier)
    assert calls==['full'] and w.read(identifier)['phases']['opening']['state']=='skipped'

def test_last_chunk_threshold_waits_for_final_publication_without_opening_call(workflow):
    w,_,identifier,current,calls,payload,complete,*_=workflow
    current[0]=value('甲'*1000+'。');current[0]['finishing']=True
    w.arm(identifier,payload());assert calls==[]
    complete('甲'*1000+'。');w.tick(identifier);settled(w,identifier)
    assert calls==['full'] and w.read(identifier)['phases']['full']['result']['source_complete'] is True

def test_late_opening_cannot_overwrite_full_result(workflow):
    w,_,identifier,current,calls,payload,complete,release,entered,_,late=workflow
    release.clear();late[0]=True;current[0]=value('甲'*1000+'。');w.arm(identifier,payload());assert entered.wait(2)
    complete('甲'*1100+'。');w.tick(identifier);settled(w,identifier)
    release.set();settled(w,identifier,'opening');time.sleep(.05)
    state=w.read(identifier);assert calls.count('opening')==calls.count('full')==1
    assert state['phases']['opening']['result'] is None and state['phases']['full']['state']=='completed'

def test_cancel_prevents_later_automatic_requests_and_new_task_identity_is_required(workflow):
    w,_,identifier,current,calls,payload,complete,*_=workflow;w.arm(identifier,payload());w.cancel(identifier)
    complete('甲'*1100+'。');w.tick(identifier);assert calls==[]
    with pytest.raises(HTTPException):w.arm(identifier,payload())

def test_opening_failure_does_not_block_asr_or_full(workflow):
    w,module,identifier,current,calls,payload,complete,_,_,fail,*_=workflow
    fail[0]=True;current[0]=value('甲'*1000+'。');w.arm(identifier,payload());settled(w,identifier,'opening')
    assert module.lookup(identifier)['state']=='running'
    complete('甲'*1100+'。');w.tick(identifier);settled(w,identifier);assert calls==['opening','full']

def test_attempt_change_discards_old_result_and_explicit_resume_only_runs_uncalled_phase(workflow):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    current[0]=value('甲'*1000+'。');w.arm(identifier,payload());settled(w,identifier,'opening')
    item=module.lookup(identifier);item['asr_attempt_id']='b'*32;module.save(item);current[0]=value('甲'*1100+'。',attempt='b'*32)
    w.tick(identifier);assert w.read(identifier)['state']=='superseded'
    w.arm(identifier,payload(resume_uncalled_phases=True));complete('甲'*1200+'。');w.tick(identifier);settled(w,identifier)
    assert calls==['opening','full'] and w.read(identifier)['phases']['opening']['result'] is None

def test_wrong_destination_or_missing_consent_never_calls_provider(workflow):
    w,_,identifier,_,calls,payload,*_=workflow
    for extras in ({'allow_text_upload':False},{'destination_fingerprint':'wrong'}):
        with pytest.raises(HTTPException):w.arm(identifier,payload(**extras))
    assert calls==[]

def test_arm_before_attempt_can_be_replayed_after_binding_without_duplicate_calls(workflow):
    w,module,identifier,current,calls,payload,*_=workflow
    item=module.lookup(identifier);item['asr_attempt_id']=None;module.save(item)
    current[0]=value('甲'*998+'。',attempt=None);intent=payload();w.arm(identifier,intent)
    item['asr_attempt_id']='a'*32;module.save(item);current[0]=value('甲'*998+'。');w.tick(identifier)
    assert w.arm(identifier,intent)['attempt_id']=='a'*32 and calls==[]

def test_asr_cancel_marker_stops_new_calls_even_before_public_state_changes(workflow):
    w,module,identifier,current,calls,payload,*_=workflow;w.arm(identifier,payload())
    atomic_json(module.project_folder(module.lookup(identifier))/'asr_cancel.json',{'attempt_id':'a'*32})
    current[0]=value('甲'*1000+'。');w.tick(identifier);settled(w,identifier,'opening')
    assert calls==[] and w.read(identifier)['state']=='cancelled'

def test_full_template_is_snapshotted_at_arm_not_reloaded_later(workflow,monkeypatch):
    w,_,identifier,_,_,payload,complete,*_=workflow
    template={'id':'custom','name':'自定义','version':1,'body':'旧模板'}
    monkeypatch.setattr(w.analysis,'template',lambda _:dict(template))
    original_factory=w.analysis.provider_factory;captured=[]
    def factory():
        p=original_factory();original=p.generate_stream
        def generate(messages,cancel,delta):
            captured.append(json.loads(messages[1]['content'])['template'])
            return original(messages,cancel,delta)
        p.generate_stream=generate;return p
    monkeypatch.setattr(w.analysis,'provider_factory',factory)
    w.arm(identifier,payload(full_template_id='custom'));template.update(version=2,body='新模板')
    complete('甲项目下周开始。');w.tick(identifier);settled(w,identifier)
    assert captured==['旧模板']

def test_restart_does_not_replay_a_reserved_request(workflow):
    w,_,identifier,current,calls,payload,complete,*_=workflow
    current[0]=value('甲'*1000+'。');w.arm(identifier,payload());settled(w,identifier,'opening')
    w.recover();assert w.read(identifier)['state']=='interrupted'
    w.arm(identifier,payload(resume_uncalled_phases=True));complete('甲'*1200+'。');w.tick(identifier);settled(w,identifier)
    assert calls==['opening','full']

def test_optional_correction_empty_result_is_once_and_explicit(workflow):
    w,_,identifier,_,calls,payload,complete,*_=workflow;complete('甲项目下周开始。')
    w.arm(identifier,payload(correction_enabled=True));settled(w,identifier,'correction');w.tick(identifier)
    assert calls==['full','correction'] and w.corrections(identifier)['proposals']==[]

def test_large_terminal_event_references_phase_document_instead_of_unbounded_line(workflow):
    w,_,identifier,_,_,payload,*_=workflow;w.arm(identifier,payload())
    doc=w.load(identifier);doc['phases']['full']['result']={'text':'中文'*40000}
    w.save(doc,'analysis_completed',phase='full',generation_id='mock-large',result=doc['phases']['full']['result'],validated=True)
    event=w.events(identifier,0)[-1]
    assert event['document_ref'] and event['result_available'] and 'result' not in event
    assert w.read(identifier)['phases']['full']['result']==doc['phases']['full']['result']

def test_http_workflow_event_contract_and_reversible_correction_decisions(workflow,monkeypatch):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    live=module.workflow_service;monkeypatch.setattr(live,'watch',False)
    monkeypatch.setattr(live,'snapshot_reader',lambda j:copy.deepcopy(current[0]))
    fingerprint=payload()['destination_fingerprint']
    class Provider:
        model='workflow-mock'
        def __init__(self):self.fingerprint=fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            source=json.loads(messages[1]['content'])['sources'][0]
            if 'suggestions' in messages[0]['content']:
                calls.append('correction');return {'suggestions':[proposal()]}
            calls.append('full');delta('{"points":')
            return {'points':[{'claim':'模拟结论','citations':[{'segment_id':source['id'],'quote':'今天'}]}],'uncertainty':''}
    monkeypatch.setattr(module.analysis_service,'provider_factory',Provider)
    # Reuse the fixture's authenticated local client; no server or network provider.
    from fastapi.testclient import TestClient
    complete('今天的狠好。');before=copy.deepcopy(module.lookup(identifier)['transcript'])
    with TestClient(module.app,base_url='http://127.0.0.1:8765') as client:
        assert client.get(f'/api/jobs/{identifier}/transcript-progress').status_code==401
        cap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'}).json()['capability'];client.headers['X-SoundQuill-Session']=cap
        progress=client.get(f'/api/jobs/{identifier}/transcript-progress').json()
        assert progress['native_streaming'] is False and progress['stable_char_count']==6 and progress['segments'][0]['segment_id']=='seg000001'
        intent=payload(correction_enabled=True)
        assert client.post(f'/api/jobs/{identifier}/analysis-workflow',json=intent).status_code==200
        settled(live,identifier,'correction')
        events=[json.loads(line) for line in client.get(f'/api/jobs/{identifier}/analysis-workflow/events').text.splitlines()]
        drafts=[e for e in events if e['type']=='analysis_delta']
        assert drafts and all(e['phase']=='full' and e['provisional'] and not e['validated'] for e in drafts)
        assert [e['seq'] for e in events]==list(range(1,len(events)+1))
        assert any(e.get('pipeline_phase')=='map' for e in events) and all(e.get('phase')!='map' for e in events)
        corrections=client.get(f'/api/jobs/{identifier}/corrections').json();p=corrections['proposals'][0]
        route=f'/api/jobs/{identifier}/corrections/{p["proposal_id"]}/decision'
        assert client.post(route,json={'decision':'accepted','source_digest':'wrong'}).status_code==409
        accepted=client.post(route,json={'decision':'accepted','source_digest':corrections['source_digest']}).json()
        assert accepted['view'][0]['display_text']=='今天的很好。' and accepted['view'][0]['parts'][1]['annotation_color']=='blue'
        rejected=client.post(route,json={'decision':'rejected','source_digest':corrections['source_digest']}).json()
        assert rejected['view'][0]['display_text']==before['text'] and module.lookup(identifier)['transcript']==before
        assert client.post(f'/api/jobs/{identifier}/analysis-workflow',json=intent).status_code==200 and calls==['full','correction']

def test_readonly_checkpoint_snapshot_rejects_stale_or_tampered_chunks(tmp_path):
    attempt='a'*32;descriptor={'sample_rate':16000,'channels':1,'frames':16000,'chunk_frames':16000,'provider':'nano',
        'audio_sha256':'audio','input_preparation':{'source_sha256':'source'},'alignment_code_sha256':REVIEWED_ALIGNMENT}
    store=ChunkStore(tmp_path,descriptor)
    outputs=[{'text':'甲。','timestamps':[{'token':'甲','start_time':0.,'end_time':.5},{'token':'。','start_time':.5,'end_time':1.}]}]
    store.save(0,0,16000,16000,outputs);atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':attempt})
    atomic_json(tmp_path/'asr_progress.json',{'attempt_id':attempt,'checkpoint_signature':store.signature,'completed_chunks':1})
    job={'state':'running','asr_attempt_id':attempt,'input_preparation':{'audio_sha256':'audio','frames':16000,'source_sha256':'source'}}
    before={p:p.read_bytes() for p in tmp_path.rglob('*.json')};v=snapshot(job,tmp_path)
    assert v['stable_char_count']==2 and not v['complete'] and not v['native_streaming']
    assert before=={p:p.read_bytes() for p in tmp_path.rglob('*.json')}
    assert snapshot({**job,'asr_attempt_id':'b'*32},tmp_path)['stable_char_count']==0
    chunk=store.root/'chunk-000000.json';r=json.loads(chunk.read_text());r['chunk']['output'][0]['text']='篡改';atomic_json(chunk,r)
    assert snapshot(job,tmp_path)['stable_char_count']==0

def proposal(**overrides):
    return {'segment_id':'seg000001','start_char':3,'end_char':4,'before':'狠','after':'很','reason':'语法建议，待人工核对',
            'confidence':.95,'kind':'spelling','evidence':[{'segment_id':'seg000001','quote':'今天的狠好。'}],**overrides}

def test_corrections_are_reversible_overlays_with_original_time_and_unicode_mapping():
    original=transcript('今天的狠好。');before=copy.deepcopy(original);checked=validate_proposals({'suggestions':[proposal()]},original)
    p=checked['proposals'][0];assert p['needs_review'] and p['status']=='suggested'
    assert overlay(original,[p])[0]['display_text']==original['text']
    p['status']='accepted';v=overlay(original,[p])[0];assert v['display_text']=='今天的很好。' and v['parts'][1]['annotation']=='［原文：狠］' and v['parts'][1]['annotation_color']=='blue'
    p['status']='rejected';assert overlay(original,[p])[0]['display_text']==before['text'] and original==before

@pytest.mark.parametrize('changes',[{'segment_id':'missing'},{'start_char':-1},{'end_char':100},{'before':'猜测原文'},
    {'evidence':[{'segment_id':'missing','quote':'狠'}]},{'evidence':[{'segment_id':'seg000001','quote':'不存在'}]}])
def test_corrections_reject_unknown_sources_and_invalid_ranges(changes):
    with pytest.raises(ValueError):validate_proposals({'suggestions':[proposal(**changes)]},transcript('今天的狠好。'))

def test_names_numbers_and_unsupported_guesses_are_not_auto_accepted():
    for text,kind in [('张三','proper_name'),('0.75欧','number'),('某词','uncertain')]:
        t=transcript(text);p=proposal(start_char=0,end_char=len(text),before=text,after='待核实',kind=kind,evidence=[])
        r=validate_proposals({'suggestions':[p]},t)['proposals'][0]
        assert r['needs_review'] and r['status']=='suggested' and overlay(t,[r])[0]['display_text']==text


@pytest.mark.parametrize('boundary',['disconnect','credential-reflection','cancel','restart','source-change'])
def test_verified_workflow_map_is_durable_before_next_call(workflow,monkeypatch,boundary):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    complete('合成事实。'*3000)
    w.analysis.api_config['input_budget_bytes']=8192
    fingerprint=w.analysis.configuration()['destination_fingerprint']
    class PartialProvider:
        model='workflow-mock'
        def __init__(self):self.fingerprint=fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            calls.append('full-map')
            if len(calls)==2:
                delta('{"points":')
                if boundary=='credential-reflection':
                    error=ValueError('synthetic credential reflection')
                    error.code='credential_reflection';error.partial_result={'draft':{'text':'UNVERIFIED-ERROR-FRAGMENT'}}
                    raise error
                raise ConnectionError('synthetic second-call disconnect')
            source=json.loads(messages[1]['content'])['sources'][0]
            return {'points':[{'claim':'首块已核对','citations':[{'segment_id':source['id'],'quote':source['text'][:5]}]}],'uncertainty':''}
    monkeypatch.setattr(w.analysis,'provider_factory',PartialProvider)
    saved=[];save=w.save
    def at_boundary(doc,kind=None,**fields):
        save(doc,kind,**fields)
        if kind=='analysis_stage' and fields.get('completed_units')==1 and not saved:
            checkpoint=w.load(identifier)['phases']['full'].get('partial_result')
            saved.append(checkpoint)
            if boundary=='cancel':w.cancel(identifier)
            elif boundary=='restart':w.recover()
            elif boundary=='source-change':
                current[0]=value('新的合成来源。'*3000,complete=True)
    monkeypatch.setattr(w,'save',at_boundary)
    original=copy.deepcopy(module.lookup(identifier)['transcript'])
    w.arm(identifier,payload(correction_enabled=True))
    document=settled(w,identifier);entry=document['phases']['full']
    assert saved and saved[0] and saved[0]['completed_source_chunks']==1
    assert entry['state']=={'disconnect':'failed','credential-reflection':'failed','cancel':'cancelled','restart':'interrupted','source-change':'superseded'}[boundary]
    assert entry['result'] is None and entry['reserved'] is True
    if boundary=='disconnect':assert entry['draft']['text']=='{"points":' and entry['draft']['validated'] is False
    else:assert entry['draft'] is None
    if boundary=='source-change':
        assert entry.get('partial_result') is None
    else:
        partial=entry['partial_result']
        assert partial['complete'] is False and partial['draft'] is None
        assert partial['completed_source_chunks']==len(partial['verified_reports'])==1
        assert partial['total_source_chunks']>1 and partial['verified_reports'][0]['points'][0]['claim']=='首块已核对'
        assert partial['source_revision']==entry['input_revision'] and partial['generation_id']==entry['generation_id']
        assert partial['attempt_id']==document['attempt_id'] and partial['analysis_scope']=='full'
        w.recover()
        assert w.read(identifier)['phases']['full']['partial_result']==partial
    w.tick(identifier)
    assert calls==['full-map']*(2 if boundary in ('disconnect','credential-reflection') else 1)
    assert document['phases']['correction']['reserved'] is False
    assert module.lookup(identifier)['transcript']==original
    events=w.events(identifier,0)
    checkpoints=[e for e in events if e['type']=='analysis_checkpoint']
    assert len(checkpoints)==1 and checkpoints[0]['completed_source_chunks']==1
    assert all('partial_result' not in e and len(json.dumps(e,ensure_ascii=False).encode())<65536 for e in events)
    assert 'UNVERIFIED-ERROR-FRAGMENT' not in json.dumps(document,ensure_ascii=False)
