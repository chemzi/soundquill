"""Offline choice-0 completion evidence; all responses and credentials are synthetic."""
import asyncio
import copy
import json
import threading
import time

import httpx
import pytest

import backend.providers as module
from backend.providers import AnalysisAPIError,OpenAICompatibleProvider

KEY='SYNTHETIC-PROVIDER-DIAGNOSTICS-ONLY-abcdefghijk'
ANSWER={'points':[{'claim':'合成要点 '+str(i),'citations':[{'segment_id':'seg000001','quote':'合成来源'}]} for i in range(8)],'uncertainty':'仅为合成测试'}
RAW=json.dumps(ANSWER,ensure_ascii=False,separators=(',',':'))
DONE=b'data: [DONE]\n\n'


def frame(value,ending='\n'):
    return ('data: '+json.dumps(value,ensure_ascii=False)+ending+ending).encode()


def choice(content='',reason=None,index=0,**delta):
    return {'index':index,'delta':{'content':content,**delta},'finish_reason':reason}


def event(content='',reason=None,index=0):
    return frame({'choices':[choice(content,reason,index)]})


class Chunks(httpx.AsyncByteStream):
    def __init__(self,chunks,error=None):
        self.chunks=chunks;self.error=error;self.closed=False

    async def __aiter__(self):
        for item in self.chunks:
            yield item
        if self.error:raise self.error

    async def aclose(self):self.closed=True


def provider(stream,**limits):
    requests=[]
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,stream=stream)
    value=OpenAICompatibleProvider('https://example.invalid/v1','synthetic',KEY,
        transport=httpx.MockTransport(handle),**limits)
    return value,requests


@pytest.mark.parametrize('reason,terminal,code,transport',[
    ('stop',DONE,None,'done'),('stop',b'',None,'eof'),
    (None,DONE,'incomplete_stream','done'),(None,b'','incomplete_stream','eof'),
    ('length',DONE,'output_length','model_finish_error'),
    ('content_filter',DONE,'content_filtered','model_finish_error'),
    ('tool_calls',DONE,'provider_finish_error','model_finish_error')])
def test_identical_closed_eight_point_json_requires_explicit_stop(reason,terminal,code,transport):
    value,requests=provider(Chunks([event(RAW,reason),terminal]))
    try:
        if code:
            with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
            assert caught.value.code==code
            assert json.loads(caught.value.partial['text'])==ANSWER
            assert caught.value.last_response_diagnostics==value.last_response_diagnostics
        else:assert value.generate([],threading.Event())==ANSWER
        diagnostics=value.last_response_diagnostics
        assert diagnostics['model_finish_reason']==reason
        assert diagnostics['transport_end']==transport
        assert diagnostics['json_parse_status']=='complete'
        assert diagnostics['answer_bytes']==len(RAW.encode())
        assert diagnostics['http_status']==200 and diagnostics['usage'] is None
        assert diagnostics['request']=={'max_tokens_sent':False,'max_tokens':None}
        assert 'max_tokens' not in requests[0] and 'stream_options' not in requests[0]
        assert 'authorization' not in value.client.headers
    finally:value.close()


def test_stop_collects_only_whitelisted_nonnegative_integer_usage():
    usage={'prompt_tokens':17,'completion_tokens':23,'total_tokens':40,
        'input_tokens':False,'output_tokens':-1,'secret':KEY,
        'prompt_tokens_details':{'cached_tokens':3,'audio_tokens':'4','other':KEY},
        'completion_tokens_details':{'reasoning_tokens':5,'audio_tokens':1.5,'rejected_prediction_tokens':0}}
    value,_=provider(Chunks([event(RAW,'stop'),frame({'choices':[],'usage':usage}),DONE]))
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['usage']=={'prompt_tokens':17,'completion_tokens':23,'total_tokens':40,
            'prompt_tokens_details':{'cached_tokens':3},'completion_tokens_details':{'reasoning_tokens':5,'rejected_prediction_tokens':0}}
        assert KEY not in json.dumps(value.last_response_diagnostics)
    finally:value.close()


@pytest.mark.parametrize('tail',[event('extra'),event('', 'length'),
    frame({'choices':[choice(reasoning_content='extra')]}),frame({'choices':[choice(role='assistant')]})])
def test_stop_freezes_content_and_first_finish_on_inconsistent_tail(tail):
    value,_=provider(Chunks([event(RAW,'stop'),tail,DONE]))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='inconsistent_stream'
        assert caught.value.partial['text']==RAW
        diagnostics=caught.value.last_response_diagnostics
        assert diagnostics['model_finish_reason']=='stop'
        assert diagnostics['transport_end']=='inconsistent_stream'
        assert diagnostics['json_parse_status']=='complete'
        assert diagnostics['answer_bytes']==len(RAW.encode())
    finally:value.close()


def test_choice_zero_only_and_other_choice_cannot_complete_answer():
    body=frame({'choices':[choice('other','length',1),choice(RAW,None,0)]})
    value,_=provider(Chunks([body,event('', 'stop',1),DONE]))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='incomplete_stream'
        assert caught.value.partial['text']==RAW
        assert value.last_response_diagnostics['model_finish_reason'] is None
    finally:value.close()
    value,_=provider(Chunks([frame({'choices':[choice(RAW,'stop',0),choice('ignored','length',1)]}),
        event('ignored again','length',1),DONE]))
    try:assert value.generate([],threading.Event())==ANSWER
    finally:value.close()


def test_single_missing_index_compatibility_and_multiple_missing_indices_rejected():
    selected=choice(RAW,'stop');selected.pop('index')
    value,_=provider(Chunks([frame({'choices':[selected]}),DONE]))
    try:assert value.generate([],threading.Event())==ANSWER
    finally:value.close()
    value,_=provider(Chunks([frame({'choices':[selected,selected]}),DONE]))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='invalid_sse'
    finally:value.close()


@pytest.mark.parametrize('error,end',[(httpx.ReadError('synthetic'),'connection_error'),
    (httpx.ReadTimeout('synthetic'),'read_timeout'),(RuntimeError('synthetic'),'tail_error')])
def test_tail_errors_do_not_erase_stop_or_complete_answer(error,end):
    value,_=provider(Chunks([event(RAW,'stop')],error))
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']==end
        assert value.last_response_diagnostics['model_finish_reason']=='stop'
        assert value.last_response_diagnostics['usage'] is None
    finally:value.close()


def test_network_failure_before_stop_keeps_closed_json_incomplete():
    value,_=provider(Chunks([event(RAW)],httpx.ReadError('synthetic')))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='connection_failed'
        assert caught.value.last_response_diagnostics['json_parse_status']=='complete'
        assert caught.value.last_response_diagnostics['model_finish_reason'] is None
    finally:value.close()


def test_invalid_json_after_stop_still_fails():
    value,_=provider(Chunks([event(RAW[:-1],'stop')],httpx.ReadError('synthetic')))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='invalid_output_json'
        assert caught.value.last_response_diagnostics['transport_end']=='connection_error'
        assert caught.value.last_response_diagnostics['json_parse_status']=='invalid'
    finally:value.close()


class Heartbeats(httpx.AsyncByteStream):
    def __init__(self,cancel=None,silent=False):self.cancel=cancel;self.silent=silent;self.closed=False;self.count=0
    async def __aiter__(self):
        yield event(RAW,'stop')
        if self.cancel:self.cancel.set()
        while True:
            self.count+=1
            await asyncio.sleep(10 if self.silent else .002)
            yield b': heartbeat\n\n'
    async def aclose(self):self.closed=True


@pytest.mark.parametrize('silent',[False,True])
def test_tail_has_independent_deadline_even_with_infinite_heartbeats(monkeypatch,silent):
    monkeypatch.setattr(module,'TAIL_READ_SECONDS',.04)
    stream=Heartbeats(silent=silent);value,_=provider(stream);began=time.monotonic()
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']=='tail_timeout'
        assert time.monotonic()-began<1 and stream.closed
    finally:value.close()


def test_total_deadline_shorter_than_tail_deadline(monkeypatch):
    monkeypatch.setattr(module,'TAIL_READ_SECONDS',2)
    stream=Heartbeats(silent=True);value,_=provider(stream);value.request_timeout_seconds=.04
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']=='request_timeout'
        assert stream.closed
    finally:value.close()


def test_tail_cancel_is_never_success():
    cancel=threading.Event();stream=Heartbeats(cancel=cancel);value,_=provider(stream)
    try:
        with pytest.raises(InterruptedError) as caught:value.generate([],cancel)
        assert caught.value.last_response_diagnostics['model_finish_reason']=='stop'
        assert caught.value.last_response_diagnostics['transport_end']=='cancelled'
        assert stream.closed
    finally:value.close()


def test_tail_byte_limit_applies_within_same_network_chunk():
    body=event(RAW,'stop')+b': heartbeat\n\n'*6000+event('must not be parsed')
    value,_=provider(Chunks([body]))
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']=='tail_byte_limit'
        assert value.last_response_diagnostics['answer_bytes']==len(RAW.encode())
    finally:value.close()


def test_tail_uses_remaining_stream_budget(monkeypatch):
    prefix=event(RAW,'stop');value,_=provider(Chunks([prefix,b': tail\n\n'*30]))
    value.stream_budget_bytes=len(prefix)+20
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']=='stream_byte_limit'
    finally:value.close()


@pytest.mark.parametrize('budget_kind',['stream','tail'])
def test_exact_tail_boundary_stops_before_requesting_another_chunk(budget_kind,monkeypatch):
    prefix=event(RAW,'stop');consumed=[]
    class Exact(httpx.AsyncByteStream):
        async def __aiter__(self):
            consumed.append('answer');yield prefix
            if budget_kind=='tail':
                consumed.append('tail');yield b': 1234\n\n'
            consumed.append('unexpected');yield frame({'choices':[],'usage':{'total_tokens':9}})
    value,_=provider(Exact())
    if budget_kind=='stream':value.stream_budget_bytes=len(prefix)
    else:monkeypatch.setattr(module,'TAIL_READ_BYTES',8)
    try:
        assert value.generate([],threading.Event())==ANSWER
        assert value.last_response_diagnostics['transport_end']==('stream_byte_limit' if budget_kind=='stream' else 'tail_byte_limit')
        assert consumed==(['answer'] if budget_kind=='stream' else ['answer','tail'])
        assert value.last_response_diagnostics['usage'] is None
    finally:value.close()


@pytest.mark.parametrize('ending',['\n','\r','\r\n'])
def test_utf8_and_crlf_can_split_at_every_byte(ending):
    body=frame({'choices':[choice(RAW,'stop')]},ending)+DONE.replace(b'\n',ending.encode())
    value,_=provider(Chunks([body[i:i+1] for i in range(len(body))]))
    try:
        seen=[];assert value.generate_stream([],threading.Event(),seen.append)==ANSWER
        assert ''.join(seen)==RAW
        assert value.last_response_diagnostics['received_bytes']==len(body)
    finally:value.close()


def test_output_byte_limit_preserves_unicode_and_no_stop_success():
    raw='{"uncertainty":"'+'中文'*20000
    value,_=provider(Chunks([event(raw,'stop')]),max_output_bytes=65536)
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='output_byte_limit'
        assert len(caught.value.partial['text'].encode())<=65536
        assert caught.value.partial['text'].endswith(('中','文'))
    finally:value.close()


def test_stream_budget_before_stop_cannot_publish_closed_json():
    value,_=provider(Chunks([event(RAW),b': heartbeat\n\n'*100]))
    value.stream_budget_bytes=len(event(RAW))+20
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='oversized_stream'
        assert caught.value.last_response_diagnostics['transport_end']=='stream_byte_limit'
    finally:value.close()


def test_diagnostics_reset_between_calls_and_preflight_failures():
    calls=[]
    def handle(request):
        calls.append(json.loads(request.content))
        if len(calls)==1:return httpx.Response(200,content=event(RAW,'stop')+frame({'choices':[],'usage':{'total_tokens':9}})+DONE)
        return httpx.Response(200,content=event(RAW,'length'))
    value=OpenAICompatibleProvider('https://example.invalid/v1','synthetic',KEY,max_output_tokens=512,transport=httpx.MockTransport(handle))
    try:
        assert value.generate([],threading.Event())==ANSWER
        first=copy.deepcopy(value.last_response_diagnostics)
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert value.last_response_diagnostics['usage'] is None and first['usage']=={'total_tokens':9}
        assert value.last_response_diagnostics['model_finish_reason']=='length'
        assert value.last_response_diagnostics['request']=={'max_tokens_sent':True,'max_tokens':512}
        assert all(request['max_tokens']==512 for request in calls)
        second=copy.deepcopy(caught.value.last_response_diagnostics)
        value.input_budget_bytes=1
        with pytest.raises(AnalysisAPIError) as preflight:value.generate([{'role':'user','content':'synthetic'}],threading.Event())
        assert preflight.value.code=='input_budget_exceeded'
        assert preflight.value.last_response_diagnostics['transport_end']=='not_started'
        assert preflight.value.last_response_diagnostics['model_finish_reason'] is None
        assert preflight.value.last_response_diagnostics['request']=={'max_tokens_sent':False,'max_tokens':None}
        assert second['model_finish_reason']=='length' and len(calls)==2
    finally:value.close()


@pytest.mark.parametrize('status,code',[(302,'http_error'),(401,'authentication'),(429,'rate_limit'),(503,'http_error')])
def test_http_diagnostics_are_safe_and_attached(status,code):
    value=OpenAICompatibleProvider('https://example.invalid/v1','synthetic',KEY,
        transport=httpx.MockTransport(lambda request:httpx.Response(status,json={'secret':KEY},headers={'secret':KEY})))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code==code
        diagnostics=caught.value.last_response_diagnostics
        assert diagnostics['http_status']==status and diagnostics['transport_end']=='http_error'
        assert KEY not in json.dumps(diagnostics) and 'headers' not in diagnostics
    finally:value.close()


@pytest.mark.parametrize('escaped',[False,True])
def test_credential_reflection_still_has_priority_and_never_retains_draft(escaped):
    raw=json.dumps({'points':[],'uncertainty':KEY})
    if escaped:raw=raw.replace(KEY,''.join('\\u%04x'%ord(char) for char in KEY))
    value,_=provider(Chunks([event(raw,'stop'),DONE]))
    try:
        with pytest.raises(AnalysisAPIError) as caught:value.generate([],threading.Event())
        assert caught.value.code=='credential_reflection' and not hasattr(caught.value,'partial')
        assert KEY not in json.dumps(caught.value.last_response_diagnostics)
    finally:value.close()
