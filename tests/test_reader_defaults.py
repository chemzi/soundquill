import copy,json,threading
from concurrent.futures import ThreadPoolExecutor
import httpx,pytest
from fastapi import HTTPException
from backend.reader_policy import budget
from backend.reader_contract import source_document,validate
from reader_v1_fixture import prompt
from backend.reader_service import ReaderService
from backend.providers import OpenAICompatibleProvider
from backend.analysis import AnalysisService
from reader_fixture import FixtureProvider,sample
from test_reader_production import make_service,wait

def test_auto_ensure_concurrent_navigation_cancel_and_restart_never_rebill(tmp_path):
    service,_=make_service(tmp_path);FixtureProvider.mode='valid';FixtureProvider.gate=None;FixtureProvider.calls=[]
    try:
        with ThreadPoolExecutor(6) as pool:docs=list(pool.map(lambda _:service.ensure('p'),range(12)))
        assert len({v['analysis']['batchId'] for v in docs})==1
        assert wait(service)['status']=='completed' and len(FixtureProvider.calls)==3
        count=len(FixtureProvider.calls);assert service.ensure('p')['automatic']=='existing'
        service.shutdown();reader=ReaderService(service.analysis)
        assert reader.ensure('p')['automatic']=='existing' and len(FixtureProvider.calls)==count
        reader.shutdown()
    finally:service.shutdown()

def test_provider_cleanup_error_cannot_steal_slots_or_lose_successful_dependencies(tmp_path):
    service,_=make_service(tmp_path);service.analysis.reader_slots=threading.BoundedSemaphore(2)
    class Local(FixtureProvider):
        mode='valid';gate=None
        def close(self):raise RuntimeError('synthetic cleanup')
    service.analysis.provider_factory=Local
    try:
        service.ensure('p');doc=wait(service)
        assert doc['status']=='completed'
        assert all(t['cleanupIssue']=='provider_close_failed' for t in doc['tasks'].values())
        slots=service.analysis.reader_slots
        assert slots.acquire(False) and slots.acquire(False)
        slots.release();slots.release()
    finally:service.shutdown()

@pytest.mark.parametrize('n,confirm',[(99999,False),(100000,False),(100001,True)])
def test_threshold_server_gate_exact_unicode_nonwhitespace(tmp_path,n,confirm):
    service,job=make_service(tmp_path)
    from backend.text_import import parse_source
    job['transcript']=parse_source({'format':'plain','text':'😀'+'甲'*(n-1)+' \n\t'})
    job['transcript']['text']='duplicated field not counted'
    source=service.source('p');assert budget(source)['characters']==n
    assert budget(source)['confirmationRequired']==confirm
    service.dispatch=lambda run:None  # admission only; zero provider calls
    payload=dict(sourceRevision=source['revision'],allow_text_upload=True,destination_fingerprint='synthetic-destination')
    try:
        if confirm:
            assert service.ensure('p')['automatic']=='budget_required'
            with pytest.raises(HTTPException) as e:service.start('p',payload)
            assert e.value.status_code==428 and not service.runs
        doc=service.start('p',{**payload,'budget_approved':True} if confirm else payload)
        assert doc['sourceRevision']==source['revision']
    finally:service.shutdown()

def test_explicit_disable_failure_cancel_and_duplicate_manual_request(tmp_path):
    service,_=make_service(tmp_path);config={**service.analysis.configuration(),'auto_start':False}
    service.analysis.configuration=lambda:dict(config)
    try:
        assert service.ensure('p')['automatic']=='disabled' and not service.runs
        config['auto_start']=True;service.dispatch=lambda run:None
        first=service.ensure('p')['analysis'];service.cancel('p')
        assert service.ensure('p')['analysis']['status']=='cancelled'
        payload=dict(sourceRevision=service.source('p')['revision'],allow_text_upload=True,destination_fingerprint=config['destination_fingerprint'],request_id='manual-fixed')
        a=service.start('p',payload);b=service.start('p',payload)
        assert a['batchId']==b['batchId']!=first['batchId']
    finally:service.shutdown()

def test_explicit_fast_to_deep_start_uses_distinct_generation_cache(tmp_path):
    from test_reader_production import start
    service,_=make_service(tmp_path);config={**service.analysis.configuration(),'deep_thinking':False}
    service.analysis.configuration=lambda:dict(config);FixtureProvider.calls=[];FixtureProvider.mode='valid';FixtureProvider.gate=None
    try:
        start(service);first=wait(service);before=len(FixtureProvider.calls)
        config['deep_thinking']=True
        start(service);second=wait(service)
        assert first['cacheKey']!=second['cacheKey'] and len(FixtureProvider.calls)==before+3
    finally:service.shutdown()

def test_settings_defaults_persist_false_and_key_remains_session_only(tmp_path):
    a=AnalysisService(lambda:tmp_path,lambda _:None,lambda _:tmp_path,threading.Lock())
    c=a.configure(dict(base_url='https://fixture.invalid/v1',model='fixture',api_key='SYNTHETIC-ONLY'))
    assert c['text_upload_approved'] and c['auto_start'] and c['preanalysis'] and not c['deep_thinking']
    a.configure(dict(base_url=c['base_url'],model=c['model'],auto_start=False,preanalysis=False))
    other=AnalysisService(lambda:tmp_path,lambda _:None,lambda _:tmp_path,threading.Lock())
    reopened=other.configuration()
    assert not reopened['auto_start'] and not reopened['preanalysis'] and not reopened['configured']
    assert b'SYNTHETIC-ONLY' not in (tmp_path/'soundquill.sqlite3').read_bytes()

@pytest.mark.parametrize('variant',['valid','speaker','uppercase','singleline','scalar','duplicate'])
def test_safe_format_variants_preserve_exact_evidence(variant):
    source=source_document(sample());unit=source['units'][0];FixtureProvider.mode='valid';FixtureProvider.gate=None
    value=FixtureProvider().generate(prompt('concise',source,unit,source_basis=True),threading.Event())
    if variant=='speaker':value.pop('speakerId')
    if variant=='scalar':value['conditionIds']=value['conditionIds'][0]
    if variant=='duplicate':value['conditionIds']*=2
    if variant=='uppercase':value='```JSON\n'+json.dumps(value)+'\n```'
    if variant=='singleline':value='```json '+json.dumps(value)+' ```'
    got=validate(value,'concise',source,unit,source_basis=True)
    assert got['conditionIds']==[unit['sentences'][-1]['id']] and got['speakerId'] is None

@pytest.mark.parametrize('field,bad',[('sourceId','foreign'),('conditionIds',['unknown'])])
def test_robustness_never_guesses_foreign_source_or_evidence(field,bad):
    source=source_document(sample());unit=source['units'][0]
    value=FixtureProvider().generate(prompt('concise',source,unit,source_basis=True),threading.Event());value[field]=bad
    with pytest.raises(ValueError):validate(value,'concise',source,unit,source_basis=True)

@pytest.mark.parametrize('host,model,deep,expected',[
 ('api.deepseek.com','deepseek-v4-flash',False,{'type':'disabled'}),
 ('api.deepseek.com','deepseek-v4-flash',True,{'type':'enabled'}),
 ('fixture.invalid','deepseek-v4-flash',False,None)])
def test_real_adapter_vendor_capability_payload_with_mock_transport(host,model,deep,expected):
    calls=[]
    def handler(request):
        p=json.loads(request.content);calls.append(p)
        assert p.get('thinking')==expected
        assert p['response_format']=={'type':'json_object'}
        return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'{"ok":true}'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n\n')
    provider=OpenAICompatibleProvider('https://'+host+'/v1',model,'SYNTHETIC-KEY',transport=httpx.MockTransport(handler));provider.deep_thinking=deep
    try:
        assert provider.generate([],threading.Event())=={'ok':True} and len(calls)==1
        assert provider.last_response_diagnostics['first_content_seconds']>=0
    finally:provider.close()
