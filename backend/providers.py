"""Shared replaceable analysis provider boundary; cloud calls require app consent.

Configuration schema reserves an OpenAI-compatible adapter. It deliberately
does not read credentials, construct an external client or grant consent.
"""
from typing import Protocol, Callable
from urllib.parse import urlsplit
import hashlib,json,time,httpx
from .summary import OllamaProvider,SummaryUnavailable

class AnalysisProvider(Protocol):
    model:str
    def check_ready(self): ...
    def generate(self,messages,cancel): ...
    def generate_stream(self,messages,cancel,on_delta:Callable[[str],None]): ...
    def close(self): ...

def build_provider(config)->AnalysisProvider:
    name=config.get('analysis_provider','openai-compatible')
    if name=='ollama':raise SummaryUnavailable('本地LLM分析已按用户决定暂停。请配置云API分析接口。')
    if name=='openai-compatible':
        options=config.get('openai_compatible')
        if not isinstance(options,dict):raise SummaryUnavailable('外部分析接口缺少base_url/model配置；尚未启用。')
        url=options.get('base_url');model=options.get('model')
        if not isinstance(url,str) or not isinstance(model,str) or not model.strip():raise SummaryUnavailable('外部分析接口缺少base_url/model配置；尚未启用。')
        parsed=urlsplit(url)
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise SummaryUnavailable('外部base_url必须为不含凭据/查询参数的HTTPS地址；尚未启用。')
        if options.get('auth_source','session-memory')!='session-memory':raise SummaryUnavailable('外部认证仅预留会话内存来源，不读取磁盘凭据。')
        raise SummaryUnavailable(f'外部接口 {parsed.hostname} 尚未启用；需要用户明确选择发送目的地与内容。本版本不读取凭据或外发数据。')
    raise SummaryUnavailable('未知分析provider；请配置兼容OpenAI格式的分析API。')

class OpenAICompatibleProvider:
    requires_text_consent=True
    def __init__(self,base_url,model,api_key,transport=None):
        # Reuse schema validation without enabling its legacy configuration path.
        try:build_provider({'analysis_provider':'openai-compatible','openai_compatible':{'base_url':base_url,'model':model}})
        except SummaryUnavailable as error:
            if '尚未启用；需要用户明确选择' not in str(error):raise
        self.model=model;self.base_url=base_url.rstrip('/')
        self.fingerprint=hashlib.sha256((self.base_url+'\n'+model).encode()).hexdigest()
        self.has_key=isinstance(api_key,str) and 0<len(api_key)<=4096 and '\r' not in api_key and '\n' not in api_key
        self.client=httpx.Client(base_url=self.base_url+'/',headers={'Authorization':'Bearer '+api_key} if self.has_key else {},transport=transport,trust_env=False,follow_redirects=False,timeout=httpx.Timeout(15,connect=5))
    def check_ready(self):
        if not self.has_key:raise SummaryUnavailable('请由用户输入本次会话的API密钥；不会读取其他应用凭据。')
    def generate(self,messages,cancel):return self.generate_stream(messages,cancel,lambda value:None)
    def generate_stream(self,messages,cancel,on_delta):
        self.check_ready();content='';finished=False;deadline=time.monotonic()+120
        try:
            if cancel.is_set():raise InterruptedError()
            with self.client.stream('POST','chat/completions',json={'model':self.model,'messages':messages,'stream':True,'response_format':{'type':'json_object'},'temperature':0,'max_tokens':1536}) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if cancel.is_set():raise InterruptedError()
                    if time.monotonic()>deadline:raise TimeoutError('分析请求超时。')
                    if not line.startswith('data:'):continue
                    value=line[5:].strip()
                    if value=='[DONE]':finished=True;break
                    event=json.loads(value)
                    if 'error' in event:raise SummaryUnavailable('API返回错误，未发布结果。')
                    for choice in event.get('choices',[]):
                        if choice.get('finish_reason') not in (None,'stop'):raise ValueError('API输出被截断或未正常完成。')
                        delta=choice.get('delta',{}).get('content') or ''
                        if not isinstance(delta,str):raise ValueError('API流格式无效。')
                        content+=delta
                        if len(content)>64000:raise ValueError('回答超过限制。')
                        if delta:on_delta(delta)
                if not finished:raise ValueError('API流未完整结束，未发布结果。')
        except httpx.HTTPError:raise SummaryUnavailable('API连接或响应失败，未发布结果；请检查用户配置。')
        return json.loads(content)
    def close(self):self.client.close()
