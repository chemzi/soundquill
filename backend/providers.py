"""User-configured analysis, explicit budgets and safe partial retention."""
from typing import Protocol,Callable
from urllib.parse import urlsplit,urlunsplit
import asyncio,copy,hashlib,json,time,re,httpx
from .analysis_budget import DEFAULTS,budgets
from .summary import SummaryUnavailable
from .draft_guard import DraftGuard

REQUEST_TOTAL_SECONDS=DEFAULTS['request_timeout_seconds']
MAX_EVENT_BYTES=2097152
MAX_STREAM_BYTES=DEFAULTS['stream_budget_bytes']
TAIL_READ_SECONDS=2
TAIL_READ_BYTES=65536
FINISH_REASONS={'stop','length','content_filter','tool_calls','function_call'}
USAGE_FIELDS={'prompt_tokens','completion_tokens','total_tokens','input_tokens','output_tokens'}
USAGE_DETAILS={'prompt_tokens_details':{'cached_tokens','audio_tokens'},
               'completion_tokens_details':{'reasoning_tokens','audio_tokens','accepted_prediction_tokens','rejected_prediction_tokens'}}

def timeout_kind(error):
    for cls,name in ((httpx.ConnectTimeout,'connect_timeout'),(httpx.ReadTimeout,'read_timeout'),(httpx.WriteTimeout,'write_timeout'),(httpx.PoolTimeout,'pool_timeout')):
        if isinstance(error,cls):return name
    return 'idle_timeout' if isinstance(error,httpx.TimeoutException) else 'connection_error'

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
        self.last_response_diagnostics=None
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
    def check_output_credentials(self,value):
        if self._reflected(value):raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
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
        diagnostics={'model_finish_reason':None,'transport_end':'not_started','json_parse_status':'not_attempted',
            'http_status':None,'received_bytes':0,'answer_bytes':0,'usage':None,
            'request':{'max_tokens_sent':False,'max_tokens':None}}
        self.last_response_diagnostics=diagnostics
        state={'parts':[],'output_bytes':0,'received_bytes':0,'model_stopped':False,'diagnostics':diagnostics,'started':time.monotonic()}
        def publish(value):
            # Bound NDJSON event size even when a quarantined JSON string is huge.
            for begin in range(0,len(value),8192):
                if cancel.is_set():raise InterruptedError()
                on_delta(value[begin:begin+8192])
        state['draft_guard']=DraftGuard(self._key,self._safe_partial,publish,
            lambda:AnalysisAPIError('API回答的JSON字符串无效，未发布结果。','invalid_output_json'))
        try:
            self.check_ready()
            actual_bytes=len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
            if actual_bytes>self.input_budget_bytes:
                error=AnalysisAPIError(f'输入超限：本次请求 {actual_bytes:,} UTF-8 字节，上限 {self.input_budget_bytes:,} 字节；尚未发送。请在“文件 → 分析服务”调整“输入 UTF-8 字节”，或缩短材料后重试。此值不是模型上下文 token 上限，也不代表自动分块。','input_budget_exceeded')
                error.actual_input_bytes=actual_bytes;error.input_budget_bytes=self.input_budget_bytes
                raise error
            if cancel.is_set():raise InterruptedError()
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
            except httpx.HTTPError as error:
                diagnostics['transport_end']=timeout_kind(error)
                raise AnalysisAPIError('API连接中断或无数据等待超时；可查看已保留部分，不会自动重试。','connection_failed',True) from None
            parse_started=time.monotonic()
            try:output=json.loads(content,object_pairs_hook=self._pairs)
            except json.JSONDecodeError:
                diagnostics['json_parse_status']='invalid'
                raise AnalysisAPIError('API回答不是完整有效JSON；保留安全草稿供查看。','invalid_output_json') from None
            diagnostics['json_parse_status']='complete'
            diagnostics['json_parse_seconds']=round(time.monotonic()-parse_started,6)
            self.check_output_credentials(content)
            self.check_output_credentials(output)
            if cancel.is_set():raise InterruptedError()
            state['draft_guard'].finish()
            if cancel.is_set():raise InterruptedError()
            return output
        except Exception as error:
            original=error
            if isinstance(error,InterruptedError):diagnostics['transport_end']='cancelled'
            try:
                content=''.join(state['parts'])
                if content and diagnostics['json_parse_status']=='not_attempted':
                    try:json.loads(content,object_pairs_hook=self._pairs)
                    except (ValueError,UnicodeError):diagnostics['json_parse_status']='invalid'
                    else:diagnostics['json_parse_status']='complete'
                if getattr(error,'code',None)!='credential_reflection':
                    partial=self._safe_partial(content)
                    if partial:error.partial=partial
            except Exception as protected:error=protected
            diagnostics.update(received_bytes=state['received_bytes'],answer_bytes=state['output_bytes'])
            error.last_response_diagnostics=copy.deepcopy(diagnostics)
            if error is original:raise
            raise error from None
        finally:
            diagnostics.update(received_bytes=state['received_bytes'],answer_bytes=state['output_bytes'])
    async def _bounded_request(self,messages,cancel,state):
        async def cancellation():
            while not cancel.is_set():await asyncio.sleep(.05)
        request=asyncio.create_task(self._read_bytes(messages,cancel,time.monotonic()+self.request_timeout_seconds,state))
        cancelled=asyncio.create_task(cancellation())
        try:
            done,_=await asyncio.wait({request,cancelled},timeout=self.request_timeout_seconds,return_when=asyncio.FIRST_COMPLETED)
            if cancel.is_set():raise InterruptedError()
            if request in done:return await request
            if state['model_stopped']:
                state['diagnostics']['transport_end']='request_timeout'
                return ''.join(state['parts'])
            state['diagnostics']['transport_end']='request_timeout'
            raise AnalysisAPIError('分析请求达到所选总时限；保留安全部分，不会自动重试。','request_timeout',True)
        finally:
            state['diagnostics']['transport_cleanup_started_unix']=time.time()
            if cancel.is_set():state['diagnostics']['cancel_observed_unix']=time.time()
            for task in (request,cancelled):
                if not task.done():task.cancel()
            await asyncio.gather(request,cancelled,return_exceptions=True)
            state['diagnostics']['transport_cleanup_finished_unix']=time.time()
    async def _read_bytes(self,messages,cancel,deadline,state):
        if self.client.is_closed:self.client=self._new_client()
        diagnostics=state['diagnostics']
        pending=b'';fields=[];event_bytes=0;finished=False;first_line=True
        consumed_bytes=0;accepted_bytes=0;tail_start=None;tail_deadline=None
        def usage(value):
            if not isinstance(value,dict):return
            valid=lambda number:type(number) is int and 0<=number<=9223372036854775807
            selected={key:number for key,number in value.items() if key in USAGE_FIELDS and valid(number)}
            for key,allowed in USAGE_DETAILS.items():
                if isinstance(value.get(key),dict):
                    details={name:number for name,number in value[key].items() if name in allowed and valid(number)}
                    if details:selected[key]=details
            if selected:
                previous=diagnostics['usage'] or {}
                for key,value in selected.items():
                    if isinstance(value,dict):previous[key]={**previous.get(key,{}),**value}
                    else:previous[key]=value
                diagnostics['usage']=previous
        def dispatch():
            nonlocal fields,event_bytes,finished,tail_start,tail_deadline
            if not fields:return
            raw=b'\n'.join(fields);fields=[];event_bytes=0
            if raw.strip()==b'[DONE]':diagnostics['transport_end']='done';finished=True;return
            try:event=json.loads(raw.decode('utf-8'))
            except (ValueError,UnicodeError):raise AnalysisAPIError('API事件不是有效UTF8 JSON，保留此前安全部分。','invalid_sse') from None
            if not isinstance(event,dict):raise AnalysisAPIError('API流格式无效。','invalid_sse')
            if 'error' in event:raise AnalysisAPIError('API流返回错误；保留此前安全部分。','stream_error')
            choices=event.get('choices',[])
            if not isinstance(choices,list):raise AnalysisAPIError('API流格式无效。','invalid_sse')
            for choice in choices:
                if not isinstance(choice,dict):raise AnalysisAPIError('API流格式无效。','invalid_sse')
                # Legacy single-choice services may omit index. Never guess among alternatives.
                index=choice.get('index',0 if len(choices)==1 else None)
                if type(index) is not int or index<0:raise AnalysisAPIError('API流格式无效。','invalid_sse')
                if index!=0:continue
                change=choice.get('delta',{})
                if not isinstance(change,dict):raise AnalysisAPIError('API流格式无效。','invalid_sse')
                reason=choice.get('finish_reason')
                if state['model_stopped']:
                    if any(value is not None and value!='' for value in change.values()) or reason is not None and reason!='stop':
                        diagnostics['transport_end']='inconsistent_stream'
                        raise AnalysisAPIError('API在完成标记后继续输出或改变结束原因，未发布结果；已保留此前安全回答。','inconsistent_stream')
                    continue
                if reason is not None and diagnostics['model_finish_reason'] is None:
                    diagnostics['model_finish_reason']=reason if isinstance(reason,str) and reason in FINISH_REASONS else 'other'
                delta=change.get('content') or ''
                if not isinstance(delta,str):raise AnalysisAPIError('API流格式无效。','invalid_sse')
                if delta:
                    if 'first_content_seconds' not in diagnostics:diagnostics['first_content_seconds']=round(time.monotonic()-state['started'],6)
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
                if reason=='stop':
                    state['model_stopped']=True;tail_start=consumed_bytes
                    tail_deadline=min(deadline,time.monotonic()+TAIL_READ_SECONDS)
                elif reason=='length':
                    diagnostics['transport_end']='model_finish_error'
                    raise AnalysisAPIError('模型达到输出token上限，回答尚未完整；已保留安全部分，可调整预算后重试。','output_length')
                elif reason is not None:
                    diagnostics['transport_end']='model_finish_error'
                    raise AnalysisAPIError('模型未正常完成回答；已保留安全部分。','content_filtered' if reason=='content_filter' else 'provider_finish_error')
            usage(event.get('usage'))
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
            nonlocal pending,consumed_bytes,finished
            while pending and not finished:
                remaining=min(self.stream_budget_bytes,tail_start+TAIL_READ_BYTES)-consumed_bytes if tail_start is not None else None
                if remaining is not None and remaining<=0:
                    diagnostics['transport_end']='stream_byte_limit' if consumed_bytes>=self.stream_budget_bytes else 'tail_byte_limit'
                    finished=True;break
                lf=pending.find(b'\n');cr=pending.find(b'\r');positions=[v for v in (lf,cr) if v>=0]
                if not positions:
                    if remaining is not None and len(pending)>=remaining:
                        diagnostics['transport_end']='stream_byte_limit' if consumed_bytes+remaining>=self.stream_budget_bytes else 'tail_byte_limit'
                        finished=True
                    break
                index=min(positions)
                if pending[index:index+1]==b'\r' and index==len(pending)-1 and not eof:break
                count=2 if pending[index:index+2]==b'\r\n' else 1
                if remaining is not None and index+count>remaining:
                    diagnostics['transport_end']='stream_byte_limit' if consumed_bytes+remaining>=self.stream_budget_bytes else 'tail_byte_limit'
                    finished=True;break
                raw,pending=pending[:index],pending[index+count:];consumed_bytes+=index+count;line(raw)
            if len(pending)>self.max_event_bytes and not finished:raise AnalysisAPIError('单个API事件达到保护上限；保留之前安全部分。','oversized_event')
        try:
            async with self.client:
                payload={'model':self.model,'messages':messages,'stream':True,'response_format':{'type':'json_object'}}
                # Documented DeepSeek V4 control only; never send vendor options to
                # arbitrary compatible endpoints. Model selection stays unchanged.
                if urlsplit(self.base_url).hostname=='api.deepseek.com' and (self.model.startswith('deepseek-v4') or self.model in ('deepseek-flash','deepseek-pro')):
                    payload['thinking']={'type':'enabled' if getattr(self,'deep_thinking',False) else 'disabled'}
                if self.max_output_tokens is not None:payload['max_tokens']=self.max_output_tokens
                diagnostics['request']={'max_tokens_sent':'max_tokens' in payload,'max_tokens':payload.get('max_tokens')}
                diagnostics['transport_end']='reading'
                async with self.client.stream('POST','chat/completions',json=payload) as response:
                    diagnostics['http_status']=response.status_code
                    if not 200<=response.status_code<300:diagnostics['transport_end']='http_error'
                    response.raise_for_status()
                    chunks=response.aiter_bytes().__aiter__()
                    while not finished:
                        if cancel.is_set():raise InterruptedError()
                        if tail_start is not None and consumed_bytes>=min(self.stream_budget_bytes,tail_start+TAIL_READ_BYTES):
                            diagnostics['transport_end']='stream_byte_limit' if consumed_bytes>=self.stream_budget_bytes else 'tail_byte_limit'
                            break
                        remaining=(tail_deadline if tail_deadline is not None else deadline)-time.monotonic()
                        if remaining<=0:
                            diagnostics['transport_end']='request_timeout' if time.monotonic()>=deadline else 'tail_timeout'
                            if state['model_stopped']:break
                            raise AnalysisAPIError('分析请求达到所选总时限。','request_timeout',True)
                        try:chunk=await asyncio.wait_for(chunks.__anext__(),timeout=remaining)
                        except StopAsyncIteration:
                            consume(eof=True)
                            if not finished:diagnostics['transport_end']='eof'
                            break
                        except asyncio.TimeoutError:
                            diagnostics['transport_end']='request_timeout' if time.monotonic()>=deadline else 'tail_timeout'
                            if state['model_stopped']:break
                            raise AnalysisAPIError('分析请求达到所选总时限。','request_timeout',True) from None
                        except httpx.HTTPError as error:
                            diagnostics['transport_end']=timeout_kind(error)
                            if state['model_stopped']:break
                            raise
                        if cancel.is_set():raise InterruptedError()
                        state['received_bytes']+=len(chunk)
                        if chunk:
                            diagnostics.setdefault('first_byte_seconds',round(time.monotonic()-state['started'],6))
                            diagnostics['last_data_seconds']=round(time.monotonic()-state['started'],6)
                        allowed=max(0,self.stream_budget_bytes-accepted_bytes)
                        pending+=chunk[:allowed];accepted_bytes+=min(len(chunk),allowed)
                        try:consume()
                        except AnalysisAPIError as error:
                            if state['model_stopped'] and error.code not in ('inconsistent_stream','credential_reflection'):
                                diagnostics['transport_end']=error.code;break
                            raise
                        if len(chunk)>allowed and not finished:
                            diagnostics['transport_end']='stream_byte_limit'
                            if state['model_stopped']:break
                            raise AnalysisAPIError('响应流达到所选字节预算；保留此前安全部分。','oversized_stream')
                    if cancel.is_set():raise InterruptedError()
                    if not state['model_stopped']:raise AnalysisAPIError('API流未提供正常模型完成标记，回答尚未完整；保留此前安全部分。','incomplete_stream',True)
        except Exception as error:
            if cancel.is_set():raise InterruptedError() from None
            if isinstance(error,InterruptedError):raise
            if state['model_stopped'] and getattr(error,'code',None) not in ('inconsistent_stream','credential_reflection'):
                if isinstance(error,httpx.HTTPError):diagnostics['transport_end']='idle_timeout' if isinstance(error,httpx.TimeoutException) else 'connection_error'
                else:diagnostics['transport_end']='tail_error'
            else:
                if diagnostics['transport_end']=='reading':
                    code=getattr(error,'code',None)
                    diagnostics['transport_end']=code if code in ('output_byte_limit','oversized_event','invalid_sse','stream_error') else 'aborted'
                raise
        finally:self.client.headers.pop('Authorization',None)
        return ''.join(state['parts'])
    def close(self):
        try:
            if not self.client.is_closed:asyncio.run(self.client.aclose())
        finally:self.client.headers.pop('Authorization',None);self._key='';self.has_key=False
