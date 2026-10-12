import pytest
import httpx,json,threading
from backend.providers import build_provider
from backend.summary import SummaryUnavailable

def test_shared_local_boundary_and_external_schema_never_connects():
    with pytest.raises(SummaryUnavailable,match='缺少'):build_provider({})
    with pytest.raises(SummaryUnavailable,match='暂停'):build_provider({'analysis_provider':'ollama'})
    with pytest.raises(SummaryUnavailable,match='缺少'):build_provider({'analysis_provider':'openai-compatible'})
    with pytest.raises(SummaryUnavailable,match='HTTPS'):build_provider({'analysis_provider':'openai-compatible','openai_compatible':{'base_url':'https://user:secret@example.invalid/v1','model':'configured'}})
    with pytest.raises(SummaryUnavailable,match='不读取凭据或外发'):build_provider({'analysis_provider':'openai-compatible','openai_compatible':{'base_url':'https://example.invalid/v1','model':'configured','auth_source':'session-memory'}})
    with pytest.raises(SummaryUnavailable,match='未知'):build_provider({'analysis_provider':'unknown'})

def test_cloud_adapter_mock_stream_and_no_credential_persistence():
    from backend.providers import OpenAICompatibleProvider
    def handler(request):
        assert str(request.url)=='https://example.invalid/v1/chat/completions'
        payload=json.loads(request.content);assert payload['stream'] and 'think' not in payload
        return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'{"points":[],"uncertainty":"不足"}'},'finish_reason':'stop'}]},ensure_ascii=False)+'\n\ndata: [DONE]\n\n')
    provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(handler));provider.check_ready();seen=[]
    assert provider.generate_stream([],threading.Event(),seen.append)['points']==[] and seen
    assert provider.requires_text_consent;provider.close()

@pytest.mark.parametrize('status,code,retryable',[(429,'rate_limit',True),(503,'http_error',True),(401,'authentication',False)])
def test_http_errors_are_safe_and_never_automatically_retried(status,code,retryable):
    from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
    calls=[]
    def handler(request):calls.append(request);return httpx.Response(status,json={'error':'mock-only-key'},headers={'retry-after':'2'})
    provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(handler))
    with pytest.raises(AnalysisAPIError) as caught:provider.generate([],threading.Event())
    assert caught.value.code==code and caught.value.retryable==retryable and len(calls)==1
    assert 'mock-only-key' not in str(caught.value)
    if status==429:assert caught.value.retry_after_s==2
    provider.close()

def test_model_reflecting_session_key_is_not_emitted():
    from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
    body='data: '+json.dumps({'choices':[{'delta':{'content':'mock-only-key'}}]})+'\n\ndata: [DONE]\n'
    provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(lambda request:httpx.Response(200,text=body)))
    emitted=[]
    with pytest.raises(AnalysisAPIError) as caught:provider.generate_stream([],threading.Event(),emitted.append)
    assert caught.value.code=='credential_reflection' and emitted==[] and 'mock-only-key' not in str(caught.value)
    provider.close();assert 'authorization' not in provider.client.headers

def test_partial_stream_model_error_truncation_cancel_and_disconnect():
    from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
    cases=['data: {"error":{"message":"mock-only-key"}}\n','data: {"choices":[{"delta":{"content":"{}"}}]}\n','data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"length"}]}\n\ndata: [DONE]\n']
    for body in cases:
        provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(lambda request:httpx.Response(200,text=body)))
        with pytest.raises((AnalysisAPIError,ValueError)):provider.generate([],threading.Event())
        provider.close()
    cancel=threading.Event();body='data: {"choices":[{"delta":{"content":"{}"}}]}\n\ndata: [DONE]\n\n'
    provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(lambda request:httpx.Response(200,text=body)))
    with pytest.raises(InterruptedError):provider.generate_stream([],cancel,lambda value:cancel.set())
    provider.close()
    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):yield body[:30].encode();raise httpx.ReadError('controlled connection drop')
    provider=OpenAICompatibleProvider('https://example.invalid/v1','user-model','mock-only-key',transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=Broken())))
    with pytest.raises(AnalysisAPIError,match='连接中断'):provider.generate([],threading.Event())
    provider.close()
