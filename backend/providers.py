"""Shared replaceable analysis provider boundary; cloud calls require app consent.

Configuration schema reserves an OpenAI-compatible adapter. It deliberately
does not read credentials, construct an external client or grant consent.
"""
from typing import Protocol, Callable
from urllib.parse import urlsplit
import asyncio,hashlib,json,time,httpx

REQUEST_TOTAL_SECONDS=120
MAX_EVENT_BYTES=150000
MAX_STREAM_BYTES=2*1024*1024
from .summary import SummaryUnavailable

class AnalysisAPIError(SummaryUnavailable):
    def __init__(self,message,code,retryable=False,retry_after_s=None):
        super().__init__(message);self.code=code;self.retryable=retryable;self.retry_after_s=retry_after_s

class AnalysisProvider(Protocol):
    model:str
    def check_ready(self): ...
    def generate(self,messages,cancel): ...
    def generate_stream(self,messages,cancel,on_delta:Callable[[str],None]): ...
    def close(self): ...

def validate_external_endpoint(url,model):
    if not isinstance(url,str) or not isinstance(model,str) or not model.strip() or len(url)>2000 or len(model)>128:raise SummaryUnavailable('外部分析接口缺少有效base_url/model配置；尚未启用。')
    if any(ord(char)<32 or ord(char)==127 for char in url):raise SummaryUnavailable('外部base_url格式无效；尚未启用。')
    try:
        parsed=urlsplit(url);parsed.port
    except ValueError:raise SummaryUnavailable('外部base_url格式无效；尚未启用。')
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SummaryUnavailable('外部base_url必须为不含凭据/查询参数的HTTPS地址；尚未启用。')
    return parsed

def build_provider(config)->AnalysisProvider:
    name=config.get('analysis_provider','openai-compatible')
    if name=='ollama':raise SummaryUnavailable('本地LLM分析已按用户决定暂停。请配置云API分析接口。')
    if name=='openai-compatible':
        options=config.get('openai_compatible')
        if not isinstance(options,dict):raise SummaryUnavailable('外部分析接口缺少base_url/model配置；尚未启用。')
        parsed=validate_external_endpoint(options.get('base_url'),options.get('model'))
        if options.get('auth_source','session-memory')!='session-memory':raise SummaryUnavailable('外部认证仅预留会话内存来源，不读取磁盘凭据。')
        raise SummaryUnavailable(f'外部接口 {parsed.hostname} 尚未启用；需要用户明确选择发送目的地与内容。本版本不读取凭据或外发数据。')
    raise SummaryUnavailable('未知分析provider；请配置兼容OpenAI格式的分析API。')

class OpenAICompatibleProvider:
    requires_text_consent=True
    def __init__(self,base_url,model,api_key,transport=None,input_budget_bytes=8192,max_output_tokens=1536):
        validate_external_endpoint(base_url,model)
        self.model=model.strip();self.base_url=base_url.strip().rstrip('/')
        if isinstance(input_budget_bytes,bool) or not isinstance(input_budget_bytes,int) or not 4096<=input_budget_bytes<=65536:raise SummaryUnavailable('输入字节预算须为4096至65536。')
        if isinstance(max_output_tokens,bool) or not isinstance(max_output_tokens,int) or not 512<=max_output_tokens<=8192:raise SummaryUnavailable('输出token上限须为512至8192。')
        self.input_budget_bytes=input_budget_bytes;self.max_output_tokens=max_output_tokens
        self.fingerprint=hashlib.sha256((self.base_url+'\n'+self.model).encode()).hexdigest()
        self.has_key=isinstance(api_key,str) and 0<len(api_key)<=4096 and '\r' not in api_key and '\n' not in api_key
        self._key=api_key if self.has_key else '';self._transport=transport
        self.client=self._new_client()
    def _new_client(self):
        return httpx.AsyncClient(base_url=self.base_url+'/',headers={'Authorization':'Bearer '+self._key} if self.has_key else {},transport=self._transport,trust_env=False,follow_redirects=False,timeout=httpx.Timeout(15,connect=5))
    def check_ready(self):
        if not self.has_key:raise SummaryUnavailable('请由用户输入本次会话的API密钥；不会读取其他应用凭据。')
    def generate(self,messages,cancel):return self.generate_stream(messages,cancel,lambda value:None)
    def generate_stream(self,messages,cancel,on_delta):
        self.check_ready()
        if len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>self.input_budget_bytes:raise ValueError('实际消息超过输入字节预算，未发送。')
        if cancel.is_set():raise InterruptedError()
        try:
            content=asyncio.run(self._bounded_request(messages,cancel))
        except httpx.HTTPStatusError as error:
            status=error.response.status_code
            if status==429:
                try:retry_after=float(error.response.headers.get('retry-after',''))
                except ValueError:retry_after=None
                if retry_after is not None and not 0<=retry_after<=3600:retry_after=None
                raise AnalysisAPIError('API限流，未自动重试；请稍后明确重试，可能产生费用。','rate_limit',True,retry_after) from None
            if status in (401,403):raise AnalysisAPIError('API认证或权限失败，请重新输入用户配置。','authentication') from None
            raise AnalysisAPIError('API响应失败，未自动重试或发布结果。','http_error',status>=500) from None
        except httpx.HTTPError:raise AnalysisAPIError('API连接中断或超时，未自动重试或发布结果。','connection_failed',True) from None
        # Never persist raw partial deltas: a prefix or JSON escape may become a
        # credential only after another event or after JSON decoding.
        def reflected(value):
            if isinstance(value,str):return self._key in value
            if isinstance(value,list):return any(reflected(item) for item in value)
            if isinstance(value,dict):return any(reflected(key) or reflected(item) for key,item in value.items())
            return False
        def checked_pairs(pairs):
            # Inspect before duplicate-key last-wins can discard a reflected
            # credential that remains recoverable from the raw draft.
            if any(reflected(key) or reflected(item) for key,item in pairs):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
            return dict(pairs)
        output=json.loads(content,object_pairs_hook=checked_pairs)
        if self._key in content or reflected(output):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
        if cancel.is_set():raise InterruptedError()
        if content:on_delta(content)
        if cancel.is_set():raise InterruptedError()
        return output
    async def _bounded_request(self,messages,cancel):
        async def cancellation():
            while not cancel.is_set():await asyncio.sleep(.05)
        request=asyncio.create_task(self._read_bytes(messages,cancel,time.monotonic()+REQUEST_TOTAL_SECONDS))
        cancelled=asyncio.create_task(cancellation())
        try:
            done,_=await asyncio.wait({request,cancelled},timeout=REQUEST_TOTAL_SECONDS,return_when=asyncio.FIRST_COMPLETED)
            if cancel.is_set():raise InterruptedError()
            if request in done:return await request
            raise AnalysisAPIError('分析请求超过总时限，未自动重试或发布结果。','request_timeout',True)
        finally:
            for task in (request,cancelled):
                if not task.done():task.cancel()
            await asyncio.gather(request,cancelled,return_exceptions=True)
    async def _read_bytes(self,messages,cancel,deadline):
        if self.client.is_closed:self.client=self._new_client()
        content='';pending=b'';received=0;finished=False
        def line(raw):
            nonlocal content,finished
            if cancel.is_set():raise InterruptedError()
            if time.monotonic()>=deadline:raise AnalysisAPIError('分析请求超过总时限，未自动重试或发布结果。','request_timeout',True)
            if len(raw)>MAX_EVENT_BYTES:raise AnalysisAPIError('API事件超过限制，未发布。','oversized_event')
            if not raw.startswith(b'data:'):return
            value=raw[5:].strip()
            if value==b'[DONE]':finished=True;return
            event=json.loads(value.decode('utf-8'))
            if not isinstance(event,dict):raise ValueError('API流格式无效。')
            if 'error' in event:raise AnalysisAPIError('API流返回错误，未发布结果。','stream_error')
            for choice in event.get('choices',[]):
                if choice.get('finish_reason') not in (None,'stop'):raise ValueError('API输出被截断或未正常完成。')
                delta=choice.get('delta',{}).get('content') or ''
                if not isinstance(delta,str):raise ValueError('API流格式无效。')
                content+=delta
                if len(content)>64000:raise ValueError('回答超过限制。')
                if self._key and self._key in content:raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
        try:
            async with self.client:
                async with self.client.stream('POST','chat/completions',json={'model':self.model,'messages':messages,'stream':True,'response_format':{'type':'json_object'},'temperature':0,'max_tokens':self.max_output_tokens}) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        if cancel.is_set():raise InterruptedError()
                        if time.monotonic()>=deadline:raise AnalysisAPIError('分析请求超过总时限，未自动重试或发布结果。','request_timeout',True)
                        received+=len(chunk)
                        if received>MAX_STREAM_BYTES:raise AnalysisAPIError('API流超过总字节限制，未发布。','oversized_stream')
                        # SSE permits CR, LF and CRLF. Empty extra lines from
                        # CRLF are ignored; escaped JSON \r bytes are unchanged.
                        pending+=chunk.replace(b'\r',b'\n')
                        while b'\n' in pending:
                            raw,pending=pending.split(b'\n',1);line(raw.rstrip(b'\r'))
                            if finished:break
                        if finished:break
                        if len(pending)>MAX_EVENT_BYTES:raise AnalysisAPIError('API事件超过限制，未发布。','oversized_event')
                    if pending and not finished:line(pending.rstrip(b'\r'))
                    if not finished:raise AnalysisAPIError('API流未完整结束，未自动重试或发布结果。','incomplete_stream',True)
        finally:self.client.headers.pop('Authorization',None)
        return content
    def close(self):
        try:
            if not self.client.is_closed:asyncio.run(self.client.aclose())
        finally:self.client.headers.pop('Authorization',None);self._key='';self.has_key=False
