import asyncio,json,threading,time
import httpx,pytest
from backend.providers import OpenAICompatibleProvider,AnalysisAPIError
from test_analysis import analysis,session,submit,wait
from test_provider_safety import configure,approve,sse,KEY

def test_first_safe_json_fragment_arrives_before_delayed_remainder():
    first='{"points":[],"uncertainty":';last='"资料不足。"}'
    seen=[];times=[];start=time.monotonic()
    class Bytes(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield sse([first],finish=False).split('data: [DONE]')[0].encode()
            assert seen and time.monotonic()-start<.2
            await asyncio.sleep(.25)
            yield sse([last]).encode()
    provider=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes())))
    try:
        output=provider.generate_stream([],threading.Event(),lambda s:(seen.append(s),times.append(time.monotonic()-start)))
        assert ''.join(seen)==first+last and output['points']==[]
        assert times[0]<.2 and times[-1]>=.25
    finally:provider.close()

def test_large_utf8_string_is_checked_then_emitted_as_bounded_fragments():
    content=json.dumps({'points':[],'uncertainty':'中文资料'*20000},ensure_ascii=False)
    provider=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,text=sse([content]))))
    seen=[]
    try:
        provider.generate_stream([],threading.Event(),seen.append)
        assert ''.join(seen)==content and max(len(s.encode()) for s in seen)<=32768
    finally:provider.close()

@pytest.mark.parametrize('escaped',[False,True])
def test_late_credential_is_quarantined_even_when_split_one_character_at_a_time(escaped):
    prefix='{"points":[],"uncertainty":"safe earlier text", "extra":"'
    secret=''.join('\\u%04x'%ord(c) for c in KEY) if escaped else KEY
    class Bytes(httpx.AsyncByteStream):
        async def __aiter__(self):
            for part in [prefix,*secret,'"}']:yield sse([part],finish=False).split('data: [DONE]')[0].encode()
            yield b'data: [DONE]\n\n'
    provider=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes())))
    seen=[]
    try:
        with pytest.raises(AnalysisAPIError) as e:provider.generate_stream([],threading.Event(),seen.append)
        assert e.value.code=='credential_reflection' and seen
        emitted=''.join(seen)
        assert KEY not in emitted and all(KEY[i:i+8] not in emitted for i in range(len(KEY)-7))
        assert '\\u0053' not in emitted
    finally:provider.close()

def test_incremental_sqlite_events_remain_provisional_until_citation_validation(analysis,monkeypatch):
    released=threading.Event();entered=threading.Event()
    source_id='seg000001'
    report={'points':[{'claim':'下周开始','citations':[{'segment_id':source_id,'quote':'下周开始'}]}],'uncertainty':''}
    content=json.dumps(report,ensure_ascii=False);split=content.index('下周')
    class Bytes(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield sse([content[:split]],finish=False).split('data: [DONE]')[0].encode();entered.set()
            while not released.is_set():await asyncio.sleep(.01)
            yield sse([content[split:]]).encode()
    service,client,project,sid=configure(analysis,monkeypatch,lambda config:OpenAICompatibleProvider(**config,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes()))))
    try:
        gid=submit(client,project,sid,**approve(client,project,sid)).json()['generation_id']
        assert entered.wait(2)
        events=service.events(project,gid,0);drafts=[e for e in events if e['type']=='delta']
        assert drafts and all(e['provisional'] and e['validated'] is False and e['format']=='json-draft' for e in drafts)
        assert service.generation(project,gid)['result'] is None
        released.set();wait(service,gid);assert service.generation(project,gid)['state']=='completed'
    finally:released.set()
