"""Offline regression: unset is absence on the wire, never an invented cap."""
import json,threading
import httpx,pytest
from backend.analysis_budget import budgets
from backend.providers import OpenAICompatibleProvider
from backend.analysis import AnalysisService
from backend.long_analysis import AnalysisPlan
from test_analysis import analysis

@pytest.mark.parametrize('value',[None,'','  '])
def test_unset_wire_and_resource_guards(value):
    captured=[]
    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"stop"}]}\n\n')
    provider=OpenAICompatibleProvider('https://example.invalid/v1','synthetic','SYNTHETIC-ONLY-abcdefghijk',
        max_output_tokens=value,transport=httpx.MockTransport(handle))
    try:
        assert provider.generate([],threading.Event())=={}
        assert 'max_tokens' not in captured[0] and 'temperature' not in captured[0]
        assert captured[0]['stream'] is True and captured[0]['response_format']=={'type':'json_object'}
        assert provider.max_output_bytes==2097152 and provider.request_timeout_seconds==900
    finally:provider.close()

@pytest.mark.parametrize('value',[0,False,True,-1,1.5,'512',262145])
def test_invalid_values_rejected_without_coercion(value):
    with pytest.raises(ValueError):budgets({'max_output_tokens':value})

@pytest.mark.parametrize('value',[1,512,32768,262144])
def test_explicit_value_sent_unchanged(value):
    captured=[]
    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"stop"}]}\n\n')
    provider=OpenAICompatibleProvider('https://example.invalid/v1','synthetic','SYNTHETIC-ONLY-abcdefghijk',max_output_tokens=value,transport=httpx.MockTransport(handle))
    try:
        provider.generate([],threading.Event());assert captured[0]['max_tokens']==value
    finally:provider.close()

def test_legacy_preserve_explicit_clear_reload_and_provider_switch(analysis):
    _,service,client,*_=analysis
    endpoint={'base_url':'https://example.invalid/v1','model':'synthetic','api_key':'SYNTHETIC-ONLY-abcdefghijk'}
    assert client.post('/api/settings/analysis',json={**endpoint,'max_output_tokens':32768}).json()['max_output_tokens']==32768
    previous=client.post('/api/settings/analysis',json=endpoint).json()
    assert previous['max_output_tokens']==32768
    switched=client.post('/api/settings/analysis',json={**endpoint,'base_url':'https://other.invalid/v1'}).json()
    assert switched['max_output_tokens']==32768 and switched['text_upload_approved']
    assert switched['destination_fingerprint']!=previous['destination_fingerprint']
    assert client.post('/api/settings/analysis',json={**endpoint,'max_output_tokens':None}).json()['max_output_tokens'] is None
    reopened=AnalysisService(service.data,service.lookup,service.folder,service.gpu_lock)
    assert reopened.configuration()['max_output_tokens'] is None
    assert not reopened.configuration()['configured']
    assert client.post('/api/settings/analysis',json={**endpoint,'max_output_tokens':0}).status_code==400
    assert client.get('/api/settings/analysis').json()['max_output_tokens'] is None

@pytest.mark.parametrize('copies',[1,1200])
def test_unset_plan_unknown_tokens_bounded_messages_and_execution(copies):
    transcript={'duration':1,'segments':[{'text':'合成事实。'*copies,'start':0,'end':1}]}
    plan=AnalysisPlan(transcript,'概括',{'body':'核对','version':1},[],input_budget=4096)
    assert plan.coverage['max_output_tokens_per_call'] is None and plan.coverage['max_total_output_tokens'] is None
    class Synthetic:
        def generate_stream(self,messages,cancel,delta):
            payload=json.loads(messages[1]['content'])
            return {'points':[],'uncertainty':'合成资料不足'}
    result=plan.execute(Synthetic(),threading.Event(),lambda *a,**k:None,lambda *a:None)
    assert result['api_calls']==2*len(plan.chunks)-1
    assert result['coverage']['max_total_output_tokens'] is None

def test_resource_limits_remain_required_and_cross_validated():
    assert budgets()['max_output_tokens'] is None
    for values in ({'input_budget_bytes':None},{'max_output_bytes':0},{'request_timeout_seconds':None},
                   {'max_output_bytes':2097152,'stream_budget_bytes':1048576},
                   {'request_timeout_seconds':30,'idle_timeout_seconds':60}):
        with pytest.raises(ValueError):budgets(values)
