import json,threading
import httpx,pytest
from backend.summary import OllamaProvider,SummaryUnavailable,summarize,validate

TRANSCRIPT={'duration':8,'segments':[{'text':'甲项目决定下周开始。','start':0,'end':3},{'text':'乙项目需要先确认预算。','start':4,'end':8}]}

def answer(key='seg000001',quote='下周开始',claim='甲项目下周开始'):
    return {'points':[{'claim':claim,'citations':[{'segment_id':key,'quote':quote}]}]}

def test_local_provider_missing_service_and_model():
    def disconnected(request):raise httpx.ConnectError('offline',request=request)
    provider=OllamaProvider(transport=httpx.MockTransport(disconnected))
    with pytest.raises(SummaryUnavailable,match='尚未就绪'):provider.check_ready()
    provider.close()
    provider=OllamaProvider(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'models':[]})))
    with pytest.raises(SummaryUnavailable,match='缺少模型'):provider.check_ready()
    provider.close()
    with pytest.raises(ValueError):OllamaProvider(base_url='https://example.com')
    with pytest.raises(ValueError):OllamaProvider(model='large:cloud')

def test_stream_contract_local_options_and_unload():
    def handler(request):
        if request.url.path=='/api/tags':return httpx.Response(200,json={'models':[{'name':'qwen3:4b'}]})
        payload=json.loads(request.content)
        assert payload['keep_alive']==0 and payload['stream'] and payload['think'] is False
        output=json.dumps(answer(),ensure_ascii=False)
        return httpx.Response(200,text=json.dumps({'message':{'content':output},'done':True},ensure_ascii=False)+'\n')
    provider=OllamaProvider(transport=httpx.MockTransport(handler))
    result=summarize(TRANSCRIPT,provider,threading.Event())
    assert result['points'][0]['citations'][0]['start']==0 and result['points'][0]['citations'][0]['end']==3
    assert result['accuracy_status']=='requires-human-review'
    provider.close()

def test_chunk_merge_keeps_original_citations_and_rejects_fabrication(monkeypatch):
    import backend.summary as module
    original=module.source_chunks
    monkeypatch.setattr(module,'source_chunks',lambda transcript:original(transcript,limit=15))
    class Controlled:
        model='controlled-test'
        def __init__(self):self.calls=0
        def check_ready(self):pass
        def generate(self,messages,cancel):
            self.calls+=1
            if self.calls==2:return answer('seg000002','确认预算','乙项目先确认预算')
            return answer()
    provider=Controlled()
    result=summarize(TRANSCRIPT,provider,threading.Event())
    assert provider.calls==3 and result['points'][0]['citations'][0]['segment_id']=='seg000001'
    sources,_=original(TRANSCRIPT)
    with pytest.raises(ValueError,match='不匹配'):validate(answer(quote='虚构结论'),sources)
    with pytest.raises(ValueError):validate(answer(key='seg999999'),sources)
    with pytest.raises(ValueError):summarize({'duration':1,'segments':[]},provider,threading.Event())

def test_cancel_and_incomplete_stream_never_publish():
    cancel=threading.Event();cancel.set()
    provider=OllamaProvider(transport=httpx.MockTransport(lambda request:httpx.Response(200,text='')))
    with pytest.raises(InterruptedError):provider.generate([],cancel)
    cancel.clear()
    with pytest.raises(ValueError,match='未完整'):provider.generate([],cancel)
    provider.close()
