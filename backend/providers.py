"""Shared replaceable analysis provider boundary; cloud calls require app consent.

Configuration schema reserves an OpenAI-compatible adapter. It deliberately
does not read credentials, construct an external client or grant consent.
"""
from typing import Protocol, Callable
from urllib.parse import urlsplit
import hashlib,json,time,httpx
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
        self._key=api_key if self.has_key else ''
        self.client=httpx.Client(base_url=self.base_url+'/',headers={'Authorization':'Bearer '+api_key} if self.has_key else {},transport=transport,trust_env=False,follow_redirects=False,timeout=httpx.Timeout(15,connect=5))
    def check_ready(self):
        if not self.has_key:raise SummaryUnavailable('请由用户输入本次会话的API密钥；不会读取其他应用凭据。')
    def generate(self,messages,cancel):return self.generate_stream(messages,cancel,lambda value:None)
    def generate_stream(self,messages,cancel,on_delta):
        self.check_ready();content='';finished=False;deadline=time.monotonic()+120
        if len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>self.input_budget_bytes:raise ValueError('实际消息超过输入字节预算，未发送。')
        try:
            if cancel.is_set():raise InterruptedError()
            with self.client.stream('POST','chat/completions',json={'model':self.model,'messages':messages,'stream':True,'response_format':{'type':'json_object'},'temperature':0,'max_tokens':self.max_output_tokens}) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if cancel.is_set():raise InterruptedError()
                    if time.monotonic()>deadline:raise TimeoutError('分析请求超时。')
                    if not line.startswith('data:'):continue
                    if len(line)>150000:raise AnalysisAPIError('API事件超过限制，未发布。','oversized_event')
                    value=line[5:].strip()
                    if value=='[DONE]':finished=True;break
                    event=json.loads(value)
                    if 'error' in event:raise AnalysisAPIError('API流返回错误，未发布结果。','stream_error')
                    for choice in event.get('choices',[]):
                        if choice.get('finish_reason') not in (None,'stop'):raise ValueError('API输出被截断或未正常完成。')
                        delta=choice.get('delta',{}).get('content') or ''
                        if not isinstance(delta,str):raise ValueError('API流格式无效。')
                        content+=delta
                        if len(content)>64000:raise ValueError('回答超过限制。')
                        if self._key and self._key in content:raise AnalysisAPIError('API输出包含会话密钥，已拒绝保留或发布。','credential_reflection')
                        if delta:on_delta(delta)
                if not finished:raise AnalysisAPIError('API流未完整结束，未自动重试或发布结果。','incomplete_stream',True)
        except httpx.HTTPStatusError as error:
            status=error.response.status_code
            if status==429:
                try:retry_after=float(error.response.headers.get('retry-after',''))
                except ValueError:retry_after=None
                if retry_after is not None and not 0<=retry_after<=3600:retry_after=None
                raise AnalysisAPIError('API限流，未自动重试；请稍后明确重试，可能产生费用。','rate_limit',True,retry_after)
            if status in (401,403):raise AnalysisAPIError('API认证或权限失败，请重新输入用户配置。','authentication')
            raise AnalysisAPIError('API响应失败，未自动重试或发布结果。','http_error',status>=500)
        except httpx.HTTPError:raise AnalysisAPIError('API连接中断或超时，未自动重试或发布结果。','connection_failed',True)
        return json.loads(content)
    def close(self):
        try:self.client.close()
        finally:self.client.headers.pop('Authorization',None);self._key=''
