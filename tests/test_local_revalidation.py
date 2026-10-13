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
