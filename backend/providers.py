"""User-configured analysis, explicit budgets and safe partial retention."""
from typing import Protocol,Callable
from urllib.parse import urlsplit,urlunsplit
import asyncio,hashlib,json,time,re,httpx
from .analysis_budget import DEFAULTS,budgets
from .summary import SummaryUnavailable
from .draft_guard import DraftGuard

REQUEST_TOTAL_SECONDS=DEFAULTS['request_timeout_seconds']
MAX_EVENT_BYTES=2097152
MAX_STREAM_BYTES=DEFAULTS['stream_budget_bytes']

class AnalysisAPIError(SummaryUnavailable):
    def __init__(self,message,code,retryable=False,retry_after_s=None,http_status=None):
        super().__init__(message);self.code=code;self.retryable=retryable;self.retry_after_s=retry_after_s;self.http_status=http_status

class AnalysisProvider(Protocol):
    model:str
    def check_ready(self): ...
    def generate(self,messages,cancel): ...
    def generate_stream(self,messages,cancel,on_delta:Callable[[str],None]): ...
    def close(self): ...

def validate_external_endpoint(url,model):
    if not isinstance(url,str) or not isinstance(model,str) or not model.strip() or len(url)>2000 or len(model)>128:raise SummaryUnavailable('外部分析接口缺少有效base_url/model配置；尚未启用。')
    if any(ord(char)<32 or ord(char)==127 for char in url):raise SummaryUnavailable('外部base_url格式无效；尚未启用。')
    try:parsed=urlsplit(url);parsed.port
    except ValueError:raise SummaryUnavailable('外部base_url格式无效；尚未启用。')
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SummaryUnavailable('外部base_url必须为不含凭据/查询参数的HTTPS地址；尚未启用。')
    return parsed

def normalize_base_url(url,model):
    if isinstance(url,str):url=url.strip()
    parsed=validate_external_endpoint(url,model);path=parsed.path.rstrip('/');suffix='/chat/completions'
    if path.endswith(suffix):
        prefix=path[:-len(suffix)]
        if prefix.endswith(suffix):raise SummaryUnavailable('接口路径重复包含/chat/completions，无法确定服务根地址；请核对完整地址，未保存或发送。')
        normalized=str(httpx.URL(urlunsplit((parsed.scheme,parsed.netloc,prefix,'','')))).rstrip('/')
        # Strip exactly one literal suffix; origin and intended endpoint stay exact.
        if normalized+suffix!=str(httpx.URL(urlunsplit((parsed.scheme,parsed.netloc,path,'','')))):
            raise SummaryUnavailable('接口路径有歧义，未保存或发送。')
        return normalized,True
    return str(httpx.URL(url)).rstrip('/'),False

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
    def __init__(self,base_url,model,api_key,transport=None,input_budget_bytes=DEFAULTS['input_budget_bytes'],
                 max_output_tokens=DEFAULTS['max_output_tokens'],max_output_bytes=DEFAULTS['max_output_bytes'],
                 stream_budget_bytes=None,request_timeout_seconds=None,idle_timeout_seconds=DEFAULTS['idle_timeout_seconds']):
        normalized,was_completion_url=normalize_base_url(base_url,model)
        checked=budgets(dict(input_budget_bytes=input_budget_bytes,max_output_tokens=max_output_tokens,
            max_output_bytes=max_output_bytes,stream_budget_bytes=DEFAULTS['stream_budget_bytes'] if stream_budget_bytes is None else stream_budget_bytes,
            request_timeout_seconds=DEFAULTS['request_timeout_seconds'] if request_timeout_seconds is None else request_timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds))
        for name,value in checked.items():setattr(self,name,value)
        if stream_budget_bytes is None:self.stream_budget_bytes=MAX_STREAM_BYTES
        if request_timeout_seconds is None:self.request_timeout_seconds=REQUEST_TOTAL_SECONDS
        # SSE JSON may escape each decoded byte; its encoded event is not the
        # same measure as the selected decoded-answer budget.
        self.max_event_bytes=min(self.stream_budget_bytes,max(MAX_EVENT_BYTES,self.max_output_bytes*6+65536))
        self.model=model.strip();self.base_url=normalized;self.url_normalized=was_completion_url
        self.completion_url=self.base_url+'/chat/completions'
        self.fingerprint=hashlib.sha256((self.base_url+'\n'+self.model).encode()).hexdigest()
        self.has_key=isinstance(api_key,str) and 0<len(api_key)<=4096 and '\r' not in api_key and '\n' not in api_key
        self._key=api_key if self.has_key else '';self._transport=transport
        self.client=self._new_client()
    def _new_client(self):
        return httpx.AsyncClient(base_url=self.base_url+'/',headers={'Authorization':'Bearer '+self._key} if self.has_key else {},
            transport=self._transport,trust_env=False,follow_redirects=False,
            timeout=httpx.Timeout(self.idle_timeout_seconds,connect=min(10,self.idle_timeout_seconds)))
    def check_ready(self):
        if not self.has_key:raise SummaryUnavailable('请由用户输入本次会话的API密钥；不会读取其他应用凭据。')
    def generate(self,messages,cancel):return self.generate_stream(messages,cancel,lambda value:None)
    def _reflected(self,value):
        if isinstance(value,str):return bool(self._key and self._key in value)
        if isinstance(value,list):return any(self._reflected(item) for item in value)
        if isinstance(value,dict):return any(self._reflected(key) or self._reflected(item) for key,item in value.items())
        return False
    def _pairs(self,pairs):
        if any(self._reflected(key) or self._reflected(item) for key,item in pairs):
            raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
        return dict(pairs)
    def _safe_partial(self,content):
        if not content:return None
        if self._reflected(content):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
        values=[content]
        for match in re.finditer(r'"((?:[^"\\]|\\.)*)(?:"|$)',content):
            body=re.sub(r'\\(?:u[0-9a-fA-F]{0,3})?$', '',match.group(1))
            token='"'+body+'"'
            try:values.append(json.loads(token))
            except ValueError:continue
        if self._key:
            length=min(8,len(self._key))
            pieces={self._key[i:i+length] for i in range(len(self._key)-length+1)}
            if any(isinstance(value,str) and any(piece in value for piece in pieces) for value in values):
                raise AnalysisAPIError('API输出疑似包含会话密钥片段，已拒绝保留或发布。','credential_reflection')
        return {'text':content,'validated':False,'format':'json-draft'}
    def generate_stream(self,messages,cancel,on_delta):
        self.check_ready()
        if len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>self.input_budget_bytes:raise ValueError('实际消息超过输入字节预算，未发送。')
        if cancel.is_set():raise InterruptedError()
        state={'parts':[],'output_bytes':0,'received_bytes':0}
        def publish(value):
            # Bound NDJSON event size even when a quarantined JSON string is huge.
            for begin in range(0,len(value),8192):
                if cancel.is_set():raise InterruptedError()
                on_delta(value[begin:begin+8192])
        state['draft_guard']=DraftGuard(self._key,self._safe_partial,publish,
            lambda:AnalysisAPIError('API回答的JSON字符串无效，未发布结果。','invalid_output_json'))
        try:
            try:content=asyncio.run(self._bounded_request(messages,cancel,state))
            except httpx.HTTPStatusError as error:
                status=error.response.status_code
                if status==429:
                    try:retry_after=float(error.response.headers.get('retry-after',''))
                    except ValueError:retry_after=None
                    if retry_after is not None and not 0<=retry_after<=3600:retry_after=None
                    raise AnalysisAPIError('API限流（HTTP 429），未自动重试；请稍后重试，可能产生费用。','rate_limit',True,retry_after,http_status=status) from None
                if status in (401,403):raise AnalysisAPIError(f'API认证或权限失败（HTTP {status}），请重新输入用户配置。','authentication',http_status=status) from None
                raise AnalysisAPIError(f'API响应失败（HTTP {status}），未自动重试。','http_error',status>=500,http_status=status) from None
            except httpx.HTTPError:raise AnalysisAPIError('API连接中断或无数据等待超时；可查看已保留部分，不会自动重试。','connection_failed',True) from None
            try:output=json.loads(content,object_pairs_hook=self._pairs)
            except json.JSONDecodeError:raise AnalysisAPIError('API回答不是完整有效JSON；保留安全草稿供查看。','invalid_output_json') from None
            if self._reflected(content) or self._reflected(output):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
            if cancel.is_set():raise InterruptedError()
            state['draft_guard'].finish()
            if cancel.is_set():raise InterruptedError()
            return output
        except Exception as error:
            if getattr(error,'code',None)!='credential_reflection':
                partial=self._safe_partial(''.join(state['parts']))
                if partial:error.partial=partial
            raise
    async def _bounded_request(self,messages,cancel,state):
        async def cancellation():
            while not cancel.is_set():await asyncio.sleep(.05)
        request=asyncio.create_task(self._read_bytes(messages,cancel,time.monotonic()+self.request_timeout_seconds,state))
        cancelled=asyncio.create_task(cancellation())
        try:
            done,_=await asyncio.wait({request,cancelled},timeout=self.request_timeout_seconds,return_when=asyncio.FIRST_COMPLETED)
            if cancel.is_set():raise InterruptedError()
            if request in done:return await request
            raise AnalysisAPIError('分析请求达到所选总时限；保留安全部分，不会自动重试。','request_timeout',True)
        finally:
            for task in (request,cancelled):
                if not task.done():task.cancel()
            await asyncio.gather(request,cancelled,return_exceptions=True)
    async def _read_bytes(self,messages,cancel,deadline,state):
        if self.client.is_closed:self.client=self._new_client()
        pending=b'';fields=[];event_bytes=0;finished=False;first_line=True
        def dispatch():
            nonlocal fields,event_bytes,finished
            if not fields:return
            raw=b'\n'.join(fields);fields=[];event_bytes=0
            if raw.strip()==b'[DONE]':finished=True;return
            try:event=json.loads(raw.decode('utf-8'))
            except (ValueError,UnicodeError):raise AnalysisAPIError('API事件不是有效UTF8 JSON，保留此前安全部分。','invalid_sse') from None
            if not isinstance(event,dict):raise AnalysisAPIError('API流格式无效。','invalid_sse')
            if 'error' in event:raise AnalysisAPIError('API流返回错误；保留此前安全部分。','stream_error')
            choices=event.get('choices',[])
            if not isinstance(choices,list):raise AnalysisAPIError('API流格式无效。','invalid_sse')
            for choice in choices:
                if not isinstance(choice,dict) or not isinstance(choice.get('delta',{}),dict):raise AnalysisAPIError('API流格式无效。','invalid_sse')
                delta=choice.get('delta',{}).get('content') or ''
                if not isinstance(delta,str):raise AnalysisAPIError('API流格式无效。','invalid_sse')
                if delta:
                    count=len(delta.encode('utf-8'))
                    if state['output_bytes']+count>self.max_output_bytes:
                        remaining=self.max_output_bytes-state['output_bytes']
                        prefix=delta.encode('utf-8')[:remaining].decode('utf-8',errors='ignore')
                        if prefix:state['parts'].append(prefix);state['output_bytes']+=len(prefix.encode('utf-8'))
                        raise AnalysisAPIError('回答达到所选UTF8字节预算，已保留预算内部分；回答尚未完整。','output_byte_limit')
                    state['parts'].append(delta);state['output_bytes']+=count
                    tail=''.join(state['parts'][-2:])
                    if self._reflected(tail):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
                    state['draft_guard'].feed(delta)
                    if cancel.is_set():raise InterruptedError()
                reason=choice.get('finish_reason')
                if reason=='stop':finished=True
                elif reason=='length':raise AnalysisAPIError('模型达到输出token上限，回答尚未完整；已保留安全部分，可调整预算后重试。','output_length')
                elif reason is not None:raise AnalysisAPIError('模型未正常完成回答；已保留安全部分。','content_filtered' if reason=='content_filter' else 'provider_finish_error')
        def line(raw):
            nonlocal event_bytes,first_line
            if first_line:raw=raw.removeprefix(b'\xef\xbb\xbf');first_line=False
            if len(raw)>self.max_event_bytes:raise AnalysisAPIError('单个API事件达到保护上限；保留之前安全部分。','oversized_event')
            if raw==b'':dispatch();return
            if raw.startswith(b'data:'):
                data=raw[5:];data=data[1:] if data.startswith(b' ') else data
                fields.append(data);event_bytes+=len(data)+1
                if event_bytes>self.max_event_bytes:raise AnalysisAPIError('单个API事件达到保护上限；保留之前安全部分。','oversized_event')
        def consume(eof=False):
            nonlocal pending
            while pending and not finished:
                lf=pending.find(b'\n');cr=pending.find(b'\r');positions=[v for v in (lf,cr) if v>=0]
                if not positions:break
                index=min(positions)
                if pending[index:index+1]==b'\r' and index==len(pending)-1 and not eof:break
                count=2 if pending[index:index+2]==b'\r\n' else 1
                raw,pending=pending[:index],pending[index+count:];line(raw)
            if len(pending)>self.max_event_bytes and not finished:raise AnalysisAPIError('单个API事件达到保护上限；保留之前安全部分。','oversized_event')
        try:
            async with self.client:
                payload={'model':self.model,'messages':messages,'stream':True,'response_format':{'type':'json_object'}}
                if self.max_output_tokens is not None:payload['max_tokens']=self.max_output_tokens
                async with self.client.stream('POST','chat/completions',json=payload) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        if cancel.is_set():raise InterruptedError()
                        if time.monotonic()>=deadline:raise AnalysisAPIError('分析请求达到所选总时限。','request_timeout',True)
                        state['received_bytes']+=len(chunk)
                        if state['received_bytes']>self.stream_budget_bytes:raise AnalysisAPIError('响应流达到所选字节预算；保留此前安全部分。','oversized_stream')
                        pending+=chunk;consume()
                        if finished:break
                    if not finished:
                        consume(eof=True)
                        # EOF does not dispatch an event without its blank line.
                    if not finished:raise AnalysisAPIError('API流中断，回答尚未完整；保留此前安全部分。','incomplete_stream',True)
        finally:self.client.headers.pop('Authorization',None)
        return ''.join(state['parts'])
    def close(self):
        try:
            if not self.client.is_closed:asyncio.run(self.client.aclose())
        finally:self.client.headers.pop('Authorization',None);self._key='';self.has_key=False
