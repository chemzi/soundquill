"""Synthetic, CPU-only diagnostics: exact sources, immutable history, no resend."""
import copy,json,threading
import pytest
from backend import citation_diagnostics as d
from backend.analysis_preferences import INPUT_BUDGET_MIGRATION_VERSION
from backend.long_analysis import AnalysisPlan,original_sources
from backend.summary import SummaryValidationError
from test_analysis import analysis,session,submit,wait
from test_analysis_workflow import workflow,settled

SOURCE={'duration':4,'segments':[{'start':0,'end':2,'text':'甲项目下周开始。'},
                                {'start':2,'end':4,'text':'乙项目先确认预算。'}]}
META={'model_finish_reason':'stop','transport_end':'done','json_parse_status':'complete',
      'request':{'max_tokens_sent':False,'max_tokens':None},'usage':None}
def point(key='seg000001',quote='下周开始',claim='合成要点'):
    return {'claim':claim,'citations':[{'segment_id':key,'quote':quote}]}
def output(points):return {'points':points,'uncertainty':'仅为合成资料，不证明观点正确。'}
def report(value,**kw):
    return d.build_report(value,original_sources(SOURCE),raw=d.encode(value),
        identity={'generation_id':'g','call_index':1,'context':'manual','phase':'map','plan_digest':'p','source_snapshot_digest':'s'},
        metadata=META,**kw)

@pytest.mark.parametrize('bad,reason',[
    (point('seg000001','乙项目先确认预算'),'quote_mismatch'),
    (point('seg000999','下周开始'),'unknown_segment'),
    (point(quote='下周开始！'),'quote_mismatch'),
    (point(quote='多下周开始'),'quote_mismatch'),
    (point(quote='下周开始。乙项目'),'quote_mismatch'),
    (point(quote=' '),'invalid_quote')])
def test_mixed_points_never_rebind_normalize_or_drop_bad_indexes(bad,reason):
    value=output([point(),bad,point('seg000002','确认预算')]);before=d.encode(value)
    result=report(value)
    assert result['status']=='partial' and [p['index'] for p in result['points']]==[0,1,2]
    assert [p['status'] for p in result['points']]==['matched','failed','matched']
    citation=result['points'][1]['citations'][0]
    assert citation['index']==0 and citation['reason']==reason
    assert citation['segment_id']==bad['citations'][0]['segment_id']
    assert d.encode(value)==before and result['counts']['points_matched']==2
    assert result['response']['completion']=='complete' and result['response']['scope']=='unknown'

def test_one_bad_citation_does_not_make_the_point_matched():
    value=point();value['citations'].append({'segment_id':'seg000002','quote':'下周开始'})
    result=report(output([value]))
    assert result['points'][0]['status']=='failed'
    assert [c['status'] for c in result['points'][0]['citations']]==['matched','failed']
    assert result['counts']['citations_matched']==1

def test_map_range_locator_uses_original_character_offset_and_rejects_other_scope():
    source={'seg000001':{'id':'seg000001','text':'重复。范围。重复。','start':0,'end':4}}
    value=output([point(quote='重复'),point(quote='范围')])
    result=d.build_report(value,source,raw=d.encode(value),ranges=[{'segment_id':'seg000001','start_char':6,'end_char':9}],scope_known=True)
    assert result['points'][0]['citations'][0]['source_locator']['quote_start_char']==6
    assert result['points'][1]['citations'][0]['reason']=='scope_mismatch'

def test_merge_still_requires_the_exact_previously_allowed_quote():
    result=report(output([point()]),allowed={'seg000001':['甲项目']},scope_known=True)
    assert result['points'][0]['citations'][0]['reason']=='merge_citation_mismatch'

def test_legacy_source_binding_never_claims_completion_or_scope_and_is_read_only():
    raw=d.encode(output([point()]));doc={'generation_id':'legacy','state':'failed','result':None,
        'transcript_digest':d.digest(SOURCE),'partial_result':{'draft':{'text':raw,'validated':False}}}
    before=d.encode(doc);value=d.report_for_document(doc,SOURCE)
    assert value['status']=='matched' and value['response']=={'sha256':d.response_digest(raw),'completion':'unknown','scope':'unknown'}
    assert {'completion_unknown','call_scope_unknown','plan_identity_unknown'}<=set(value['issues'])
    assert d.encode(doc)==before
    changed=copy.deepcopy(SOURCE);changed['segments'][0]['text']='新来源'
    assert d.report_for_document(doc,changed)['issues']==['source_digest_mismatch']
    assert d.report_for_document(doc)['issues']==['source_snapshot_missing']

def test_capacity_keeps_counts_explicit_omissions_and_point_detail():
    value=output([point(claim='合成文字'*100) for _ in range(30)])
    result=report(value,limit=1600)
    assert d.size(result)<=1600 and result['counts']['points_total']==30
    assert result['counts']['points_matched']==30 and result['omitted_point_ranges']
    assert result['details_omitted_reason']=='diagnostic_detail_limit'
    detail=report(value,point_index=17,limit=1600)
    assert detail['points'][0]['index']==17 and detail['detail_point_index']==17

def test_provider_metadata_whitelist_does_not_keep_body_key_or_arbitrary_text():
    value=d.provider_diagnostics({**META,'api_key':'secret','body':'private','transport_end':'private error',
                                 'usage':{'total_tokens':8,'api_key':'secret','prompt_tokens':-1}})
    assert 'secret' not in d.encode(value) and 'private' not in d.encode(value)
    assert value['usage']=={'total_tokens':8}

def test_new_manual_persists_one_snapshot_and_exact_call_but_public_routes_strip_them(analysis,monkeypatch):
    module,service,client,ids,*_=analysis;calls=[]
    class Fake:
        model='synthetic'
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            calls.append(messages);self.last_response_diagnostics=copy.deepcopy(META)
            value=output([point(),point('seg000999'),point()]);delta(d.encode(value));return value
    monkeypatch.setattr(service,'provider_factory',Fake)
    sid=session(client,ids[0]);start=submit(client,ids[0],sid).json();wait(service,start['generation_id'])
    value=client.get(f"/api/jobs/{ids[0]}/chat/generations/{start['generation_id']}").json()
    assert value['state']=='failed' and value['result'] is None
    assert value['validation_report']['status']=='partial' and value['validation_report']['counts']['points_matched']==2
    assert 'analysis_source_snapshot' not in start and 'analysis_source_snapshot' not in value
    assert 'source_ranges' not in d.encode(value) and 'raw_response"' not in d.encode(value)
    raw=service.raw_generation(ids[0],start['generation_id'])
    assert raw['analysis_source_snapshot']['segments'][0]['text']=='甲项目下周开始。'
    record=raw['call_diagnostics'][0]
    assert record['source_ranges']==[{'segment_id':'seg000001','start_char':0,'end_char':len('甲项目下周开始。')}]
    assert record['response_sha256']==d.response_digest(record['raw_response'])
    before=d.encode(raw)
    detail=client.get(f"/api/jobs/{ids[0]}/chat/generations/{start['generation_id']}/diagnostics/points/2?call_index=1").json()
    assert detail['points'][0]['index']==2 and detail['points'][0]['status']=='matched'
    assert d.encode(service.raw_generation(ids[0],start['generation_id']))==before and len(calls)==1
    assert client.get(f"/api/jobs/{ids[1]}/chat/generations/{start['generation_id']}/diagnostics/points/2").status_code==404
    assert client.get(f"/api/jobs/{ids[0]}/chat/generations/{start['generation_id']}/diagnostics/points/99").status_code==404

def test_diagnostic_snapshot_and_report_limits_do_not_intercept_good_answer(analysis,monkeypatch):
    module,service,client,ids,*_=analysis;calls=[]
    monkeypatch.setattr(d,'SNAPSHOT_BYTES',1);monkeypatch.setattr(d,'REPORT_BYTES',1200)
    class Fake:
        model='synthetic'
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            calls.append(1);self.last_response_diagnostics=copy.deepcopy(META)
            value=output([point(claim='要点'*500)]);delta(d.encode(value));return value
    monkeypatch.setattr(service,'provider_factory',Fake)
    sid=session(client,ids[0]);start=submit(client,ids[0],sid).json();wait(service,start['generation_id'])
    value=service.generation(ids[0],start['generation_id'])
    assert value['state']=='completed' and len(value['result']['points'][0]['claim'])==1000 and calls==[1]
    raw=service.raw_generation(ids[0],start['generation_id'])
    assert 'analysis_source_snapshot' not in raw and raw['analysis_source_snapshot_omitted_reason']=='diagnostic_snapshot_limit'
    assert value['validation_report']['details_omitted_reason']=='diagnostic_detail_limit'

def test_plan_records_multiple_scopes_and_provider_metadata_without_cross_call_reuse():
    transcript={'duration':3,'segments':[{'start':0,'end':3,'text':'合成。'*4000}]}
    plan=AnalysisPlan(transcript,'核对',{'body':'核对','version':1},[],8192);records=[];offsets=[]
    class Fake:
        def generate_stream(self,messages,cancel,delta):
            payload=json.loads(messages[1]['content'])
            if payload['mode']=='map':
                source=payload['sources'][0];value=output([point(source['id'],source['text'][:2])])
            else:value=payload['reports'][0]
            self.last_response_diagnostics={**META,'usage':{'total_tokens':len(records)+1}}
            delta(d.encode(value));return value
    result=plan.execute(Fake(),threading.Event(),lambda *a,**k:None,lambda *a:None,
        diagnostic=records.append,diagnostic_context={'generation_id':'g','context':'manual','source_snapshot_digest':'s'})
    assert len(records)==result['api_calls'] and len(records)>1
    assert [r['call_index'] for r in records]==list(range(1,len(records)+1))
    assert [r['provider']['usage']['total_tokens'] for r in records]==list(range(1,len(records)+1))
    for r in records:
        if r['phase']=='map':offsets.extend(r['source_ranges'])
        else:assert r['merge_allowed']
    assert offsets[0]['start_char']==0 and offsets[-1]['end_char']==len(transcript['segments'][0]['text'])
    assert all(a['end_char']==b['start_char'] for a,b in zip(offsets,offsets[1:]))

def test_explicit_resource_overrides_survive_unrelated_save_and_blank_removes_only_one(analysis):
    _,service,_,_,*_=analysis
    first=service.configure({'base_url':'https://example.invalid/v1','model':'fixture','api_key':'synthetic-key','input_budget_bytes':8192})
    assert first['resource_overrides']=={'input_budget_bytes':8192}
    second=service.configure({'base_url':'https://example.invalid/v1','model':'fixture'})
    assert second['resource_overrides']==first['resource_overrides'] and second['configured']
    third=service.configure({'base_url':'https://example.invalid/v1','model':'fixture','input_budget_bytes':None})
    assert third['resource_overrides']=={} and third['max_output_tokens'] is None
    with service.db() as con:stored=json.loads(con.execute('SELECT document FROM analysis_settings WHERE id=1').fetchone()[0])
    assert stored=={
        'base_url':'https://example.invalid/v1','model':'fixture',
        'input_budget_migration_version':INPUT_BUDGET_MIGRATION_VERSION,
        **{key:first[key] for key in ('auto_start','preanalysis','deep_thinking','reader_concurrency','adaptive_concurrency')},
    }

def test_workflow_public_and_point_http_use_historical_snapshot_without_new_calls(workflow,analysis,monkeypatch):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    _,service,client,*_=analysis;live=module.workflow_service
    monkeypatch.setattr(live,'watch',False);monkeypatch.setattr(live,'snapshot_reader',lambda j:copy.deepcopy(current[0]))
    complete('甲项目下周开始。');fingerprint=payload()['destination_fingerprint']
    class Fake:
        model='synthetic'
        def __init__(self):self.fingerprint=fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            calls.append(1);self.last_response_diagnostics=copy.deepcopy(META)
            value=output([point(),point('seg000999')]);delta(d.encode(value));return value
    monkeypatch.setattr(service,'provider_factory',Fake)
    assert client.post(f'/api/jobs/{identifier}/analysis-workflow',json=payload()).status_code==200
    value=settled(live,identifier);entry=value['phases']['full']
    assert entry['state']=='failed' and entry['result'] is None and entry['validation_report']['status']=='partial'
    assert 'source_snapshot' not in entry and 'source_ranges' not in d.encode(value)
    before=d.encode(live.load(identifier))
    path=f'/api/jobs/{identifier}/analysis-workflow/phases/full/diagnostics/points/0?call_index=1'
    detail=client.get(path).json()
    assert detail['points'][0]['status']=='matched' and detail['identity']['context']=='full'
    assert d.encode(live.load(identifier))==before and calls==[1]
    assert client.get(path.replace('/points/0','/points/88')).status_code==404

def test_generation_capacity_only_omits_diagnostics_and_recomputes_point_from_existing_events(analysis,monkeypatch):
    _,service,client,ids,*_=analysis;calls=[]
    monkeypatch.setattr(d,'GENERATION_BYTES',7000)
    class Fake:
        model='synthetic'
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            calls.append(1);self.last_response_diagnostics=copy.deepcopy(META)
            value=output([point(claim='长要点'*100) for _ in range(15)]);delta(d.encode(value));return value
    monkeypatch.setattr(service,'provider_factory',Fake)
    sid=session(client,ids[0]);start=submit(client,ids[0],sid).json();wait(service,start['generation_id'])
    raw=service.raw_generation(ids[0],start['generation_id']);record=raw['call_diagnostics'][0]
    assert raw['state']=='completed' and len(raw['result']['points'])==15 and calls==[1]
    assert d.size(raw['analysis_source_snapshot'])+d.size(raw['call_diagnostics'])<7000
    assert record['details_omitted_reason']=='generation_diagnostic_limit'
    detail=client.get(f"/api/jobs/{ids[0]}/chat/generations/{start['generation_id']}/diagnostics/points/14").json()
    assert detail['points'][0]['index']==14 and detail['points'][0]['status']=='matched'
    assert detail['response']['scope']=='unknown' and 'call_scope_unknown' in detail['issues']
    assert calls==[1]

def test_provider_failure_closed_json_can_match_sources_but_remains_incomplete():
    plan=AnalysisPlan(SOURCE,'核对',{'body':'核对','version':1},[]);records=[]
    class Fake:
        def generate_stream(self,messages,cancel,delta):
            raw=d.encode(output([point()]));delta(raw)
            error=ValueError('synthetic cutoff');error.code='output_byte_limit';error.partial={'text':raw,'validated':False,'format':'json-draft'}
            error.last_response_diagnostics={**META,'transport_end':'output_byte_limit'};raise error
    with pytest.raises(ValueError):
        plan.execute(Fake(),threading.Event(),lambda *a,**k:None,lambda *a:None,diagnostic=records.append)
    assert records[0]['validation_report']['status']=='matched'
    assert records[0]['validation_report']['response']['completion']=='incomplete'
    assert records[0]['strict_validation_status']=='not_run'

def test_old_sidecar_remains_readable_with_unknown_completion_without_rewriting(tmp_path):
    from backend.analysis import AnalysisService
    from backend.revalidation import revalidate_received
    raw=d.encode(output([point()]));doc={'project_id':'p','session_id':'s','generation_id':'g','turn_id':'g',
        'state':'failed','result':None,'transcript_digest':d.digest(SOURCE),
        'coverage':{'mode':'full','source_chunks':1},'partial_result':{'draft':{'text':raw,'validated':False}}}
    service=AnalysisService(lambda:tmp_path,lambda _:{'id':'p','state':'completed','transcript':SOURCE},lambda _:tmp_path,threading.Lock())
    value=revalidate_received(doc,SOURCE);value.pop('validation_report')
    value['result'].pop('source_complete');value['result'].pop('completion_status')
    path=service.revalidation_path('p',doc);path.parent.mkdir();path.write_text(d.encode(value),encoding='utf-8');before=path.read_bytes()
    view=service.with_revalidation('p',copy.deepcopy(doc))
    assert view['local_revalidation']['result']['source_complete'] is False
    assert view['local_revalidation']['validation_report']['response']['completion']=='unknown'
    assert path.read_bytes()==before and view['state']=='failed' and view['result'] is None

def test_turn_list_shares_public_diagnostic_allowance_without_changing_answers_or_rows(analysis):
    module,service,_,ids,*_=analysis;project=ids[0];sid=service.create_session(project)['id']
    transcript=module.lookup(project)['transcript'];answer=output([point(claim='x'*1000) for _ in range(1000)])
    docs=[]
    with service.db() as con:
        for index in range(4):
            identifier=f'aggregate-{index}'
            doc={'project_id':project,'session_id':sid,'generation_id':identifier,'turn_id':identifier,
                 'state':'completed','result':answer,'transcript_digest':d.digest(transcript)}
            docs.append(doc)
            con.execute('INSERT INTO chat_turns VALUES(?,?,?,?,?,?)',(identifier,project,sid,identifier,'{}',d.encode(doc)))
        before=con.execute('SELECT id,document FROM chat_turns ORDER BY rowid').fetchall()
    assert 4*d.size(d.report_for_document(docs[0],transcript))>d.PUBLIC_BYTES
    turns=service.turns(project,sid)
    assert sum(d.public_diagnostic_size(turn) for turn in turns)<=d.PUBLIC_BYTES
    assert turns[0]['validation_report']['points']
    assert turns[-1]['validation_report']['details_omitted_reason']=='public_diagnostic_limit'
    assert all(turn['state']=='completed' and turn['result']==answer for turn in turns)
    detail=service.diagnostic_point(project,'aggregate-3',999)
    assert detail['points'][0]['index']==999 and detail['points'][0]['status']=='matched'
    with service.db() as con:
        assert con.execute('SELECT id,document FROM chat_turns ORDER BY rowid').fetchall()==before
        assert con.execute('SELECT COUNT(*) FROM generation_events').fetchone()[0]==0
