import pytest
import httpx,json,threading
from backend.providers import build_provider
from backend.summary import OllamaProvider,SummaryUnavailable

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
