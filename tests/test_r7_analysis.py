"""Second increment: protocol-complete mock data, never real service credentials."""
import asyncio,json,threading
import httpx,pytest
from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
from backend.analysis import AnalysisService
from backend.long_analysis import AnalysisPlan
from test_analysis import analysis,session,submit,wait

KEY='SYNTHETIC-R7-NOT-A-REAL-KEY-abcdefghijk'
def event(text='',reason=None,**fields):
    return ('data: '+json.dumps({'choices':[{'delta':{'content':text,**fields},'finish_reason':reason}]},ensure_ascii=False)+'\n\n').encode()
class Bytes(httpx.AsyncByteStream):
    def __init__(self,body,step=71):self.body,self.step=body,step
    async def __aiter__(self):
        for start in range(0,len(self.body),self.step):yield self.body[start:start+self.step]
def provider(body,**limits):return OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,
    transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=Bytes(body))),**limits)

def test_reasoning_stream_larger_than_two_mib_and_large_chinese_answer_not_discarded():
    answer={'points':[],'uncertainty':'中文完整结果。'*12000};raw=json.dumps(answer,ensure_ascii=False)
    body=event(reasoning_content='模拟推理。'*250)*700+event(raw,'stop')
    assert len(body)>2*1024*1024 and len(raw)>64000
    value=provider(body,max_output_tokens=65536,stream_budget_bytes=8*1024*1024)
    try:
        seen=[];result=value.generate_stream([],threading.Event(),seen.append)
        assert result==answer and ''.join(seen)==raw and all(len(piece)<=8192 for piece in seen)
    finally:value.close()

@pytest.mark.parametrize('ending',['\n','\r','\r\n'])
def test_multiline_sse_and_byte_split_chinese_crlf(ending):
    answer={'points':[],'uncertainty':'中文跨字节，完整。'}
    payload=json.dumps({'choices':[{'delta':{'content':json.dumps(answer,ensure_ascii=False)},'finish_reason':'stop'}]},ensure_ascii=False,indent=2)
    body=(ending.join('data: '+line for line in payload.splitlines())+ending+ending).encode()
    value=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes(body,1))))
    try:assert value.generate([],threading.Event())==answer
    finally:value.close()

def test_single_utf8_bom_at_stream_start_is_ignored():
    answer={'points':[],'uncertainty':'完整中文。'}
    value=provider(b'\xef\xbb\xbf'+event(json.dumps(answer,ensure_ascii=False),'stop'))
    try:assert value.generate([],threading.Event())==answer
    finally:value.close()

def test_large_ascii_escaped_single_event_honors_decoded_answer_budget():
    answer={'points':[],'uncertainty':'研究'*200000}
    raw=json.dumps(answer,ensure_ascii=False)
    body=('data: '+json.dumps({'choices':[{'delta':{'content':raw},'finish_reason':'stop'}]},ensure_ascii=True)+'\n\n').encode()
    assert len(body)>2097152 and len(raw.encode())<2097152
    value=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,max_output_tokens=262144,
        stream_budget_bytes=8388608,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes(body,65536))))
    try:assert value.generate([],threading.Event())==answer
    finally:value.close()

@pytest.mark.parametrize('reason,code',[('length','output_length'),('content_filter','content_filtered'),('tool_calls','provider_finish_error')])
def test_finish_reason_preserves_safe_partial_without_complete_publication(reason,code):
    raw='{"points":[],"uncertainty":"尚未写完的中文';value=provider(event(raw,reason))
    try:
        seen=[]
        with pytest.raises(AnalysisAPIError) as error:value.generate_stream([],threading.Event(),seen.append)
        assert error.value.code==code and error.value.partial['text']==raw
        # DraftGuard may publish completed JSON structure, never an unfinished string.
        assert ''.join(seen)=='{"points":[],"uncertainty":'
    finally:value.close()

def test_disconnect_and_selected_stream_limit_preserve_partial():
    raw='{"points":[],"uncertainty":"已收到的部分'
    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):yield event(raw);raise httpx.ReadError('synthetic')
    value=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Broken())))
    try:
        with pytest.raises(AnalysisAPIError) as error:value.generate([],threading.Event())
        assert error.value.code=='connection_failed' and error.value.partial['text']==raw
    finally:value.close()


def test_selected_output_byte_limit_keeps_valid_unicode_prefix_and_missing_blank_line_fails():
    value=provider(event('{"uncertainty":"'+'中文'*20000,'stop'),max_output_bytes=65536)
    try:
        with pytest.raises(AnalysisAPIError) as error:value.generate([],threading.Event())
        assert error.value.code=='output_byte_limit'
        prefix=error.value.partial['text'];assert len(prefix.encode())<=65536 and prefix.endswith(('中','文'))
    finally:value.close()
    value=provider(event('{}','stop').rstrip(b'\n')+b'\n')
    try:
        with pytest.raises(AnalysisAPIError) as error:value.generate([],threading.Event())
        assert error.value.code=='incomplete_stream'
    finally:value.close()
def test_selected_stream_limit_preserves_safe_partial():
    raw='{"points":[],"uncertainty":"已收到的部分'
    body=event(raw)+b': heartbeat\n\n'*100000
    value=provider(body,stream_budget_bytes=1048576,max_output_bytes=65536)
    try:
        with pytest.raises(AnalysisAPIError) as error:value.generate([],threading.Event())
        assert error.value.code=='oversized_stream' and error.value.partial['text']==raw
    finally:value.close()

@pytest.mark.parametrize('suffix',['','\\"','\\u0'])
def test_incomplete_escaped_credential_never_retained(suffix):
    reflected=''.join('\\u%04x'%ord(char) for char in KEY)
    value=provider(event('{"points":[],"uncertainty":"'+reflected+suffix,'length'))
    try:
        with pytest.raises(AnalysisAPIError) as error:value.generate([],threading.Event())
        assert error.value.code=='credential_reflection' and not hasattr(error.value,'partial')
    finally:value.close()

def test_budget_persistence_request_payload_and_destination_scoped_setup_consent(analysis,monkeypatch):
    module,service,client,ids,*_=analysis
    limits={'input_budget_bytes':2097152,'max_output_tokens':49152,'max_output_bytes':3145728,
            'stream_budget_bytes':100663296,'request_timeout_seconds':1200,'idle_timeout_seconds':180}
    response=client.post('/api/settings/analysis',json={'base_url':'https://example.invalid/v1','model':'mock',
        'api_key':KEY,'allow_text_upload':True,**limits});assert response.status_code==200,response.text
    config=response.json();assert config['text_upload_approved'] and all(config[k]==v for k,v in limits.items())
    reopened=AnalysisService(service.data,service.lookup,service.folder,service.gpu_lock)
    saved=reopened.configuration();assert not saved['configured'] and not saved['text_upload_approved']
    assert all(saved[k]==v for k,v in limits.items())
    for file in analysis[-1].glob('soundquill.sqlite3*'):assert KEY.encode() not in file.read_bytes()
    seen=[]
    def factory():
        def handler(request):
            seen.append(json.loads(request.content));payload=json.loads(seen[-1]['messages'][1]['content']);source=payload['sources'][0]
            answer={'points':[{'claim':'合成结论。'*13000,'citations':[{'segment_id':source['id'],'quote':source['text']}]}],'uncertainty':'模拟结果'}
            return httpx.Response(200,content=event(json.dumps(answer,ensure_ascii=False),'stop'))
        return OpenAICompatibleProvider(**service.api_config,transport=httpx.MockTransport(handler))
    monkeypatch.setattr(service,'provider_factory',factory)
    sid=session(client,ids[0]);question='完整分析当前项目。'
    preview=client.post(f'/api/jobs/{ids[0]}/chat/sessions/{sid}/preview',json={'question':question,'template_id':'summary'}).json()
    assert all(preview['coverage'][k]==v for k,v in limits.items() if k!='max_output_tokens')
    payload={'question':question,'template_id':'summary','template_version':service.template('summary')['version'],'allow_text_upload':True,'consent_mode':'configured',
             'destination_fingerprint':config['destination_fingerprint'],'transcript_digest':preview['transcript_digest'],
             'analysis_plan_digest':preview['analysis_plan_digest']}
    response=submit(client,ids[0],sid,**payload);assert response.status_code==200,response.text
    gid=response.json()['generation_id'];wait(service,gid)
    assert service.generation(ids[0],gid)['state']=='completed'
    assert seen[0]['max_tokens']==49152 and len(service.generation(ids[0],gid)['result']['points'][0]['claim'])>64000
    changed=client.post('/api/settings/analysis',json={'base_url':'https://other.invalid/v1','model':'mock','api_key':KEY,**limits}).json()
    assert changed['text_upload_approved'] and changed['destination_fingerprint']!=config['destination_fingerprint']
    stale=submit(client,ids[0],sid,**payload)
    assert stale.status_code==409 and len(seen)==1

def test_failed_later_map_retains_verified_earlier_chunks(analysis,monkeypatch):
    module,service,client,ids,*_=analysis
    job=module.lookup(ids[0]);job['transcript']['segments'][0]['text']='合成事实。'*4000;module.save(job)
    service.api_config={'input_budget_bytes':8192,'max_output_tokens':32768};service.preferences_root=str(service.data().resolve())
    class Partial:
        model='mock';calls=0
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            self.calls+=1
            if self.calls==2:
                error=AnalysisAPIError('达到输出token预算','output_length');error.partial={'text':'{"points":','validated':False};raise error
            source=json.loads(messages[1]['content'])['sources'][0]
            return {'points':[{'claim':'合成事实','citations':[{'segment_id':source['id'],'quote':source['text'][:5]}]}],'uncertainty':''}
    monkeypatch.setattr(service,'provider_factory',Partial)
    sid=session(client,ids[0]);gid=submit(client,ids[0],sid).json()['generation_id'];wait(service,gid)
    value=service.generation(ids[0],gid)
    assert value['state']=='failed' and value['result'] is None and value['error_code']=='output_length'
    assert value['partial_result']['completed_source_chunks']==1 and value['partial_result']['verified_reports'][0]['points']
    assert service.events(ids[0],gid,0)[-1]['partial_result']==value['partial_result']
