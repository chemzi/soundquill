"""Existing-answer recovery is local, additive, scoped and source-exact."""
import hashlib,json,threading
from pathlib import Path
import pytest
from fastapi import HTTPException
from backend.analysis import AnalysisService,encode
from backend.revalidation import revalidate_received
from test_llm_real_failure_regression import fixture

def document(plan,result):
    transcript={'duration':418,'segments':[{'start':2*i,'end':2*i+2,'text':f'合成资料第{i+1}段。'} for i in range(209)]}
    doc={'project_id':'job','session_id':'session','generation_id':'existing','turn_id':'existing','state':'failed','result':None,
         'transcript_digest':hashlib.sha256(encode(transcript).encode()).hexdigest(),'coverage':plan.coverage,
         'partial_result':{'draft':{'text':json.dumps(result,ensure_ascii=False),'validated':False},'verified_reports':[]}}
    return doc,transcript

def folder_callback(record):
    assert isinstance(record,dict),'App callback takes a stored job, not its ID'
    return Path(record['storage_root'])/record['id']

def test_revalidation_sidecar_never_calls_provider_or_overwrites_failed_history(tmp_path):
    plan,result=fixture();doc,transcript=document(plan,result);folder=tmp_path/'job';folder.mkdir()
    service=AnalysisService(lambda:tmp_path,lambda _:{'id':'job','storage_root':str(tmp_path),'state':'completed','transcript':transcript},folder_callback,threading.Lock())
    def forbidden():raise AssertionError('Provider must never be constructed for local recovery')
    service.provider_factory=forbidden
    with service.db() as con:
        con.execute('INSERT INTO chat_sessions VALUES(?,?,?)',('session','job','fixture-time'))
        con.execute('INSERT INTO chat_turns VALUES(?,?,?,?,?,?)',('existing','job','session','request','{}',encode(doc)))
    first=service.revalidate('job','existing');second=service.revalidate('job','existing')
    assert first==second and first['new_api_calls']==0 and not first['regenerated']
    assert len(first['result']['points'])==13 and sum(len(p['citations']) for p in first['result']['points'])==204
    with service.db() as con:
        assert con.execute('SELECT document FROM chat_turns').fetchone()[0]==encode(doc)
        assert con.execute('SELECT COUNT(*) FROM generation_events').fetchone()[0]==0
    restored=service.turns('job','session')[0]
    assert restored['state']=='failed' and restored['result'] is None and restored['local_revalidation']==first
    with pytest.raises(HTTPException) as e:service.revalidate('other-project','existing')
    assert e.value.status_code==404
    path=service.revalidation_path('job',doc);path.unlink()
    assert 'local_revalidation' not in service.generation('job','existing')  # Reversible single-file rollback.

@pytest.mark.parametrize('kind',['changed-source','partial-map','incomplete-json','invalid-quote','over-budget','active','cancelled','interrupted','output_length','incomplete_stream'])
def test_local_revalidation_never_promotes_invalid_or_partial_answer(kind):
    plan,result=fixture();doc,transcript=document(plan,result)
    if kind=='changed-source':transcript['segments'][0]['text']='来源已变化'
    if kind=='partial-map':doc['coverage']={**doc['coverage'],'mode':'full-chunked','source_chunks':2}
    if kind=='incomplete-json':doc['partial_result']['draft']['text']='{"points":['
    if kind=='invalid-quote':
        result['points'][0]['citations'][0]['quote']='不在原文'
        doc['partial_result']['draft']['text']=json.dumps(result,ensure_ascii=False)
    if kind=='over-budget':doc['partial_result']['draft']['text']=' '*2097153
    if kind=='active':doc['state']='running'
    if kind in ('cancelled','interrupted'):doc['state']=kind
    if kind in ('output_length','incomplete_stream'):doc['error_code']=kind
    with pytest.raises(ValueError):revalidate_received(doc,transcript)

@pytest.mark.parametrize('field',['quote','claim'])
def test_saved_sidecar_tampering_is_not_shown_as_verified(tmp_path,field):
    plan,result=fixture();doc,transcript=document(plan,result);folder=tmp_path/'job';folder.mkdir()
    service=AnalysisService(lambda:tmp_path,lambda _:{'id':'job','storage_root':str(tmp_path),'state':'completed','transcript':transcript},folder_callback,threading.Lock())
    with service.db() as con:con.execute('INSERT INTO chat_turns VALUES(?,?,?,?,?,?)',('existing','job','session','request','{}',encode(doc)))
    service.revalidate('job','existing');path=service.revalidation_path('job',doc)
    altered=json.loads(path.read_text())
    if field=='quote':altered['result']['points'][0]['citations'][0]['quote']='不是原文'
    else:altered['result']['points'][0]['claim']='不是原收到的结论'
    path.write_text(json.dumps(altered))
    assert 'local_revalidation' not in service.generation('job','existing')
    with pytest.raises(HTTPException):service.revalidate('job','existing')
    assert json.loads(path.read_text())==altered

def legacy_chunk():
    from backend.long_analysis import AnalysisPlan
    from backend.analysis_budget import DEFAULTS
    transcript={'duration':20,'segments':[{'text':'合成资料。'*1200,'start':0,'end':20}]}
    limits={**DEFAULTS,'input_budget_bytes':13000,'max_output_bytes':65540,'stream_budget_bytes':1048576}
    template={'body':'核对','version':1}
    plan=AnalysisPlan(transcript,'问题',template,[],13000,None,65540,limits,pipeline_version=3)
    source=plan.chunks[0][0]
    answer={'points':[{'claim':'字'*2000,'citations':[{'segment_id':source['id'],'quote':source['text'][:10]}]}],'uncertainty':'仅首块'}
    doc={'project_id':'job','session_id':'session','generation_id':'g','state':'failed','error_code':'analysis_failed',
        'question':'问题','template_snapshot':template,'analysis_plan_digest':plan.digest,'coverage':plan.coverage,
        'transcript_digest':hashlib.sha256(encode(transcript).encode()).hexdigest(),
        'progress':dict(phase='map',call_index=1,completed_units=0,total_units=len(plan.chunks)),
        'partial_result':dict(complete=False,completed_source_chunks=0,total_source_chunks=len(plan.chunks),verified_reports=[],
            draft=dict(text=json.dumps(answer,ensure_ascii=False),validated=False,format='json-draft'))}
    return doc,transcript

def test_legacy_first_map_revalidation_is_read_only_scoped_and_uses_exact_original_plan():
    from backend.revalidation import revalidate_received_chunk
    doc,transcript=legacy_chunk();before=encode(doc)
    recovered=revalidate_received_chunk(doc,transcript)
    assert encode(doc)==before and recovered['new_api_calls']==0 and recovered['regenerated'] is False
    assert recovered['state']=='locally_revalidated_partial' and recovered['result']['source_complete'] is False
    assert recovered['completed_source_chunks']==1 and recovered['total_source_chunks']==2
    assert len(recovered['result']['points'][0]['claim'])==2000

@pytest.mark.parametrize('bad',['digest','source','phase','call','progress','verified','completed','incomplete','format','limit','history','version'])
def test_legacy_partial_revalidation_fails_closed_for_missing_binding(bad):
    from backend.revalidation import revalidate_received_chunk
    doc,transcript=legacy_chunk();history=[]
    if bad=='digest':doc['analysis_plan_digest']='wrong'
    elif bad=='source':transcript['segments'][0]['text']='changed'
    elif bad=='phase':doc['progress']['phase']='reduce'
    elif bad=='call':doc['progress']['call_index']=2
    elif bad=='progress':doc.pop('progress')
    elif bad=='verified':doc['partial_result']['verified_reports']=[{}]
    elif bad=='completed':doc['partial_result']['completed_source_chunks']=1
    elif bad=='incomplete':doc['partial_result']['draft']['text']='{"points":['
    elif bad=='format':doc['partial_result']['draft']['format']='unknown'
    elif bad=='limit':doc['coverage']['max_output_bytes']=65541
    elif bad=='history':history=[dict(state='completed',generation_id='prior',question='prior',result={'points':[]})]
    elif bad=='version':doc['coverage']['report_budget_policy']='advisory-target'
    with pytest.raises(ValueError):revalidate_received_chunk(doc,transcript,history)

def test_failed_raw_draft_survives_incomplete_json_but_never_becomes_complete():
    from backend.long_analysis import AnalysisPlan
    from backend.providers import AnalysisAPIError
    plan=AnalysisPlan({'duration':1,'segments':[{'text':'合成资料。','start':0,'end':1}]},'问题',{'body':'核对','version':1},[])
    class Broken:
        def generate_stream(self,messages,cancel,delta):
            delta('{"points":[');raise AnalysisAPIError('safe','invalid_output_json')
    with pytest.raises(AnalysisAPIError) as caught:plan.execute(Broken(),threading.Event(),lambda *a,**k:None,lambda *a:None)
    assert caught.value.partial_result['draft']['text']=='{"points":[' and caught.value.partial_result['complete'] is False

def test_generation_get_derives_legacy_partial_without_any_database_write_or_provider(tmp_path):
    doc,transcript=legacy_chunk();folder=tmp_path/'job';folder.mkdir()
    service=AnalysisService(lambda:tmp_path,lambda _:{'id':'job','storage_root':str(tmp_path),'state':'completed','transcript':transcript},folder_callback,threading.Lock())
    def forbidden():raise AssertionError('No provider for GET recovery')
    service.provider_factory=forbidden
    with service.db() as con:
        con.execute('INSERT INTO chat_sessions VALUES(?,?,?)',('session','job','fixture-time'))
        con.execute('INSERT INTO chat_turns VALUES(?,?,?,?,?,?)',('g','job','session','request','{}',encode(doc)))
    view=service.generation('job','g')
    assert view['state']=='failed' and view['local_partial_revalidation']['result']['source_complete'] is False
    with service.db() as con:
        assert con.execute('SELECT document FROM chat_turns').fetchone()[0]==encode(doc)
        assert con.execute('SELECT COUNT(*) FROM generation_events').fetchone()[0]==0
    assert not list(folder.rglob('*'))
