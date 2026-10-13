"""Synthetic shape of the user's failure; no private text or external requests."""
import json,threading,hashlib
import httpx,pytest
from backend.long_analysis import AnalysisPlan,MAX_ANALYSIS_CITATIONS_PER_POINT
from backend.summary import validate,SummaryValidationError
from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
from backend.analysis import AnalysisService

def fixture():
    transcript={'duration':418,'segments':[{'start':2*i,'end':2*i+2,'text':f'合成资料第{i+1}段。'} for i in range(209)]}
    plan=AnalysisPlan(transcript,'归纳合成资料',{'id':'analyst','version':1,'body':'分析并引用来源'},[])
    counts=[8,7,19,12,18,9,6,38,6,32,22,18,9]
    result={'points':[{'claim':'合成结论','citations':[{'segment_id':f'seg{j+1:06d}','quote':transcript['segments'][j]['text']} for j in range(n)]} for n in counts],'uncertainty':'仅为结构验证'}
    return plan,result

def test_actual_13_point_204_valid_citation_shape_completes_without_retry():
    plan,result=fixture();calls=[]
    class Provider:
        def generate_stream(self,messages,cancel,delta):calls.append(messages);delta(json.dumps(result,ensure_ascii=False));return result
    finished=plan.execute(Provider(),threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert len(calls)==1 and len(finished['points'])==13
    assert sum(len(p['citations']) for p in finished['points'])==204
    assert max(len(p['citations']) for p in finished['points'])==38
    assert finished['accuracy_status']=='requires-human-review'

def test_legacy_summary_limit_and_diagnostic_remain_explicit():
    plan,result=fixture()
    with pytest.raises(SummaryValidationError) as e:validate(result,plan.sources)
    assert e.value.code=='citation_limit' and '第3条' in str(e.value) and '8' in str(e.value)

@pytest.mark.parametrize('mutation,code',[('missing','missing_citations'),('unknown','citation_mismatch'),('quote','citation_mismatch'),('limit','citation_limit')])
def test_many_citations_do_not_weaken_validation_or_lose_draft(mutation,code):
    plan,result=fixture()
    if mutation=='missing':result['points'][0]['citations']=[]
    if mutation=='unknown':result['points'][2]['citations'][-1]['segment_id']='not-an-original-id'
    if mutation=='quote':result['points'][2]['citations'][-1]['quote']='原文没有的句子'
    if mutation=='limit':result['points'][0]['citations']*=MAX_ANALYSIS_CITATIONS_PER_POINT//8+1
    class Provider:
        def generate_stream(self,messages,cancel,delta):delta(json.dumps(result,ensure_ascii=False));return result
    with pytest.raises(SummaryValidationError) as e:plan.execute(Provider(),threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert e.value.code==code and e.value.partial_result['draft']['text']
    assert not e.value.partial_result['complete'] and not e.value.partial_result['verified_reports']

@pytest.mark.parametrize('url',['https://example.invalid/chat/completions','https://example.invalid/v1/chat/completions/',
                               'https://example.invalid:8443/proxy/v1/chat/completions'])
def test_full_completion_url_normalizes_once_to_the_exact_same_endpoint(url):
    calls=[]
    def handler(req):
        calls.append(req);assert str(req.url)==url.rstrip('/')
        return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"{\\"points\\":[],\\"uncertainty\\":\\"fixture\\"}"},"finish_reason":"stop"}]}\n\n')
    provider=OpenAICompatibleProvider(url,'model','fixture-key',transport=httpx.MockTransport(handler))
    assert provider.url_normalized and provider.completion_url==url.rstrip('/')
    provider.generate([],threading.Event());assert len(calls)==1;provider.close()

def test_duplicate_completion_path_is_explicitly_rejected_without_client(monkeypatch):
    calls=[];monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:calls.append(kw))
    with pytest.raises(RuntimeError,match='路径重复'):
        OpenAICompatibleProvider('https://example.invalid/v1/chat/completions/chat/completions','model','fixture-key')
    assert not calls

@pytest.mark.parametrize('complete',['https://example.invalid/v1/chat/completions/','https://EXAMPLE.invalid:443/v1/chat/completions'])
def test_normalizing_same_endpoint_preserves_session_key_and_consent(tmp_path,complete):
    service=AnalysisService(lambda:tmp_path,lambda _:None,lambda _:tmp_path,threading.Lock())
    before=service.configure({'base_url':'https://example.invalid/v1','model':'model','api_key':'fixture-key','allow_text_upload':True})
    after=service.configure({'base_url':complete,'model':'model'})
    assert after['configured'] and after['text_upload_approved'] and after['url_normalized']
    assert after['destination_fingerprint']==before['destination_fingerprint']
    assert after['base_url']=='https://example.invalid/v1' and after['completion_url']=='https://example.invalid/v1/chat/completions'
    revoked=service.configure({'base_url':'https://example.invalid/v1/chat/completions','model':'model','allow_text_upload':False})
    assert revoked['configured'] and not revoked['text_upload_approved']

def test_http_status_is_safe_and_durable_in_terminal_without_body(tmp_path):
    plan,_=fixture();source={'state':'completed','transcript':{'duration':2,'segments':[{'text':'合成来源','start':0,'end':2}]}}
    folder=tmp_path/'job';folder.mkdir()
    service=AnalysisService(lambda:tmp_path,lambda _:source,lambda _:folder,threading.Lock())
    proceed=threading.Event()
    class Provider:
        model='fixture-model'
        def check_ready(self):pass
        def generate_stream(self,*args):
            assert proceed.wait(5)
            raise AnalysisAPIError('API响应失败（HTTP 404），未自动重试。','http_error',http_status=404)
        def close(self):pass
    service.provider_factory=Provider
    session=service.create_session('job');turn=service.start('job',session['id'],{'question':'归纳','request_id':'fixture-request','template_id':'analyst','template_version':1})
    worker=service.runs[turn['generation_id']]['thread'];proceed.set();worker.join(5)
    terminal=service.generation('job',turn['generation_id'])
    assert terminal['state']=='failed' and terminal['http_status']==404 and terminal['result'] is None
    with service.db() as con:
        event=json.loads(con.execute('SELECT document FROM generation_events WHERE generation=? ORDER BY seq DESC LIMIT 1',(turn['generation_id'],)).fetchone()[0])
    assert event['http_status']==404 and event['error_code']=='http_error'

@pytest.mark.parametrize('status',[400,401,403,404,429,503])
def test_mock_http_status_never_retains_response_body_or_key(status):
    calls=[]
    def handler(req):calls.append(req);return httpx.Response(status,json={'error':'fixture-key PRIVATE_BODY_MARKER'})
    provider=OpenAICompatibleProvider('https://example.invalid/v1','model','fixture-key',transport=httpx.MockTransport(handler))
    with pytest.raises(AnalysisAPIError) as e:provider.generate([],threading.Event())
    assert e.value.http_status==status and len(calls)==1
    assert 'fixture-key' not in str(e.value) and 'PRIVATE_BODY_MARKER' not in str(e.value)
    provider.close()
