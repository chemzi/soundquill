"""Synthetic credentials and loopback-only network regressions; no external calls."""
import asyncio, json, threading, time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import httpx, pytest
from backend.providers import OpenAICompatibleProvider, AnalysisAPIError
from test_analysis import analysis, session, submit, wait

KEY='SYNTHETIC-REVIEW-KEY-NOT-A-REAL-CREDENTIAL-123456789'

def approve(client,project,sid,**overrides):
    payload=dict(question='核对这份公开合成资料。',template_id='analyst',template_version=1)
    payload.update(overrides)
    preview=client.post(f'/api/jobs/{project}/chat/sessions/{sid}/preview',json=payload)
    assert preview.status_code==200,preview.text
    value=preview.json()
    return dict(payload,allow_text_upload=True,destination_fingerprint=value['destination']['destination_fingerprint'],transcript_digest=value['transcript_digest'],analysis_plan_digest=value['analysis_plan_digest'])

def configure(analysis,monkeypatch,factory):
    _,service,client,ids,*_=analysis
    assert client.post('/api/settings/analysis',json={'base_url':'https://example.invalid/v1','model':'mock-model','api_key':KEY}).status_code==200
    monkeypatch.setattr(service,'provider_factory',lambda:factory(service.api_config))
    sid=session(client,ids[0]);return service,client,ids[0],sid

def sse(parts,finish=True):
    body=''.join('data: '+json.dumps({'choices':[{'delta':{'content':part}}]},ensure_ascii=False)+'\n\n' for part in parts)
    if finish:body+='data: '+json.dumps({'choices':[{'index':0,'delta':{},'finish_reason':'stop'}]})+'\n\n'
    return body+'data: [DONE]\n\n'

@pytest.mark.parametrize('encoding',['split','escaped','all-escaped','object-key','duplicate-key','nested-duplicate'])
def test_reflected_key_never_reaches_delta_sqlite_or_replay(analysis,monkeypatch,encoding):
    raw=json.dumps({'points':[],'uncertainty':KEY})
    if encoding=='split':parts=[raw[:raw.index(KEY)+len(KEY)-1],raw[raw.index(KEY)+len(KEY)-1:]]
    elif encoding=='escaped':parts=[raw.replace(KEY,'\\u0053'+KEY[1:])]
    elif encoding=='all-escaped':parts=[raw.replace(KEY,''.join('\\u%04x'%ord(char) for char in KEY))]
    elif encoding=='duplicate-key':parts=['{"points":[],"uncertainty":"'+''.join('\\u%04x'%ord(char) for char in KEY)+'","uncertainty":"safe"}']
    elif encoding=='nested-duplicate':parts=['{"points":[],"uncertainty":{"discarded":["'+''.join('\\u%04x'%ord(char) for char in KEY)+'"]},"uncertainty":"safe"}']
    else:parts=[json.dumps({'points':[],KEY:'value'})]
    body=sse(parts)
    service,client,project,sid=configure(analysis,monkeypatch,lambda config:OpenAICompatibleProvider(**config,transport=httpx.MockTransport(lambda req:httpx.Response(200,text=body))))
    response=submit(client,project,sid,**approve(client,project,sid));assert response.status_code==200
    gid=response.json()['generation_id'];wait(service,gid)
    stored=service.generation(project,gid)
    assert stored['state']=='failed' and stored['error_code']=='credential_reflection' and stored['result'] is None
    events=service.events(project,gid,0)
    assert not any(event['type'] in ('delta','completed') for event in events)
    assert KEY[:-1] not in client.get(f'/api/jobs/{project}/chat/generations/{gid}/events').text
    for file in analysis[-1].glob('soundquill.sqlite3*'):assert KEY[:-1].encode() not in file.read_bytes()

@pytest.mark.parametrize('ending',['\n','\r','\r\n'])
def test_valid_fragmented_utf8_stream_and_multiple_calls_preserved(ending):
    output={'points':[],'uncertainty':'资料不足，请核对原文。'}
    text=json.dumps(output,ensure_ascii=False)
    reasoning='data: '+json.dumps({'choices':[{'delta':{'reasoning_content':'synthetic reasoning is not final JSON'}}]})+'\n\n'
    thought=reasoning.replace('\n',ending).encode();body=sse([text[:9],text[9:]]).replace('\n',ending).encode()
    class Bytes(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield thought
            await asyncio.sleep(.03)
            for index in range(0,len(body),7):yield body[index:index+7]
    provider=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=Bytes())))
    try:
        for _ in range(2):
            seen=[];assert provider.generate_stream([],threading.Event(),seen.append)==output
            assert ''.join(seen)==text and len(seen)>1 and 'authorization' not in provider.client.headers
    finally:provider.close()
    assert provider._key==''

@contextmanager
def slow_tcp(mode):
    entered=threading.Event();closed=threading.Event();stop=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            self.rfile.read(int(self.headers.get('content-length','0')))
            assert self.headers.get('Authorization')=='Bearer '+KEY
            entered.set();self.close_connection=True
            try:
                if mode!='silent-headers':
                    self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers();self.wfile.flush()
                    if mode=='line':self.wfile.write(b'data: ');self.wfile.flush()
                    elif mode=='oversized-event':
                        from backend.providers import MAX_EVENT_BYTES
                        from backend.analysis_budget import DEFAULTS
                        event_limit=max(MAX_EVENT_BYTES,DEFAULTS['max_output_bytes']*6+65536)
                        self.wfile.write(b'data: '+b'x'*(event_limit+1));self.wfile.flush()
                    elif mode=='oversized-stream':self.wfile.write(b': ignored\n'*300);self.wfile.flush()
                self.connection.settimeout(.02)
                while not stop.is_set():
                    if mode=='line':self.wfile.write(b' ');self.wfile.flush()
                    try:
                        if self.connection.recv(1)==b'':closed.set();break
                    except TimeoutError:pass
                    if stop.wait(.01):break
            except (OSError,ConnectionError):closed.set()
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.05},daemon=True);thread.start()
    try:yield server.server_address[1],entered,closed
    finally:stop.set();server.shutdown();server.server_close();thread.join(1)

class LoopbackTransport(httpx.AsyncBaseTransport):
    """Test-only route of the public synthetic endpoint to isolated HTTP TCP."""
    def __init__(self,port):self.port=port;self.inner=httpx.AsyncHTTPTransport(trust_env=False)
    async def handle_async_request(self,request):
        assert request.url.host=='example.invalid'
        request.url=request.url.copy_with(scheme='http',host='127.0.0.1',port=self.port)
        return await self.inner.handle_async_request(request)
    async def aclose(self):await self.inner.aclose()

@pytest.mark.parametrize('mode',['line','silent-body','silent-headers'])
def test_cancel_real_tcp_stops_without_line_and_releases_scheduler(analysis,monkeypatch,mode):
    with slow_tcp(mode) as (port,entered,closed):
        providers=[]
        def factory(config):
            provider=OpenAICompatibleProvider(**config,transport=LoopbackTransport(port));providers.append(provider);return provider
        service,client,project,sid=configure(analysis,monkeypatch,factory)
        gid=submit(client,project,sid,**approve(client,project,sid)).json()['generation_id']
        assert entered.wait(2);run=service.runs[gid];began=time.monotonic()
        assert client.post(f'/api/jobs/{project}/chat/generations/{gid}/cancel').status_code==200
        run['thread'].join(2)
        assert not run['thread'].is_alive() and time.monotonic()-began<2
        assert closed.wait(1) and providers[0]._key=='' and providers[0].client.is_closed
        assert service.generation(project,gid)['state']=='cancelled'
        assert not any(e['type'] in ('delta','completed') for e in service.events(project,gid,0))
        assert service.gpu_lock.acquire(blocking=False);service.gpu_lock.release()
        valid=sse(['{"points":[],"uncertainty":"资料不足。"}'])
        monkeypatch.setattr(service,'provider_factory',lambda:OpenAICompatibleProvider(**service.api_config,transport=httpx.MockTransport(lambda req:httpx.Response(200,text=valid))))
        next_gid=submit(client,project,sid,**approve(client,project,sid)).json()['generation_id'];wait(service,next_gid)
        assert service.generation(project,next_gid)['state']=='completed'

@pytest.mark.parametrize('mode',['line','silent-body','silent-headers'])
def test_independent_total_deadline_closes_real_tcp(analysis,monkeypatch,mode):
    import backend.providers as module
    with slow_tcp(mode) as (port,entered,closed):
        def bounded(config):
            provider=OpenAICompatibleProvider(**config,transport=LoopbackTransport(port));provider.request_timeout_seconds=.25;return provider
        service,client,project,sid=configure(analysis,monkeypatch,bounded)
        began=time.monotonic();gid=submit(client,project,sid,**approve(client,project,sid)).json()['generation_id']
        assert entered.wait(2);wait(service,gid)
        assert time.monotonic()-began<2 and closed.wait(1)
        stored=service.generation(project,gid);assert stored['state']=='failed' and stored['error_code']=='request_timeout'
        assert service.gpu_lock.acquire(blocking=False);service.gpu_lock.release()

@pytest.mark.parametrize('mode,code',[('oversized-event','oversized_event'),('oversized-stream','oversized_stream')])
def test_real_tcp_line_and_aggregate_limits_without_json(mode,code,monkeypatch):
    import backend.providers as module
    if mode=='oversized-stream':monkeypatch.setattr(module,'MAX_STREAM_BYTES',1024)
    with slow_tcp(mode) as (port,entered,closed):
        provider=OpenAICompatibleProvider('https://example.invalid/v1','mock',KEY,transport=LoopbackTransport(port));seen=[]
        try:
            with pytest.raises(AnalysisAPIError) as caught:provider.generate_stream([],threading.Event(),seen.append)
            assert caught.value.code==code and seen==[] and closed.wait(1)
        finally:provider.close()

def test_review_role_is_auditing_versioned_and_snapshotted(analysis,monkeypatch):
    _,service,client,ids,release,_,calls,_=analysis
    review=service.template('review');assert review['name']=='审核' and review['version']==2
    assert '审核' in review['body'] and '证据' in review['body'] and '复习' not in review['body']
    sid=session(client,ids[0]);assert submit(client,ids[0],sid,template_id='review',template_version=1).status_code==409
    release.set();gid=submit(client,ids[0],sid,template_id='review',template_version=2).json()['generation_id'];wait(service,gid)
    stored=service.generation(ids[0],gid);assert stored['state']=='completed' and stored['template_snapshot']==review
    assert json.loads(calls[-1][1]['content'])['template']==review['body']
