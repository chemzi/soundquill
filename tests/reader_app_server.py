"""Owned application/browser QA server. Isolated data, fixed synthetic provider, no credentials."""
import os,sys,json,socket,time,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
evidence=Path(sys.argv[1]).resolve();evidence.mkdir(parents=True,exist_ok=True)
os.environ['SOUNDQUILL_DATA_DIR']=str(evidence/'data')
os.environ['SOUNDQUILL_CONFIG_PATH']=str(evidence/'unconfigured-runtime.json')
os.environ['SOUNDQUILL_ASR_TRIAL']='20261017'
# Bind first; never attach to or stop someone else's application.
sock=socket.socket();sock.bind(('127.0.0.1',1420));sock.listen(128)
from backend import app as module
from reader_fixture import FixtureProvider
class BrowserProvider(FixtureProvider):
    def generate(self,messages,cancel):
        mode=evidence/'provider-mode.txt'
        type(self).mode=mode.read_text().strip() if mode.exists() else 'valid'
        for _ in range(100 if type(self).mode=='slow' else 15):
            if cancel.is_set():raise InterruptedError()
            time.sleep(.1)
        if type(self).mode=='http-error':
            import httpx
            from backend.providers import OpenAICompatibleProvider
            provider=OpenAICompatibleProvider('https://fixture.invalid/v1','fixture','synthetic-test-only',transport=httpx.MockTransport(lambda request:httpx.Response(503)))
            try:return provider.generate(messages,cancel)
            finally:provider.close()
        return super().generate(messages,cancel)
module.analysis_service.load_preferences()
module.analysis_service.api_config=dict(base_url='https://fixture.invalid/v1',model='synthetic-local',api_key='synthetic-test-only')
BrowserProvider.fingerprint=hashlib.sha256(b'https://fixture.invalid/v1\nsynthetic-local').hexdigest()
module.analysis_service.approved_destination=BrowserProvider.fingerprint
module.analysis_service.provider_factory=BrowserProvider
if not (evidence/'project-id.txt').exists():
    paragraphs=[]
    for i in range(8):
        paragraphs.append((f'第{i+1}主题：来源与条件。😀相同原句。相同原句。核对文字不是核实结论。只在来源支持的范围内判断。'+('这是公开编写的合成视频讲稿，用于验证连续阅读、等待、取消和历史恢复。讲者指出，例子有助于解释，但不能自动证明一般结论。'*25)))
    job=module.import_transcript(dict(format='plain',name='应用验收 · 合成讲稿.txt',text='\n\n'.join(paragraphs)))
    (evidence/'project-id.txt').write_text(job['id'])
import uvicorn
server=uvicorn.Server(uvicorn.Config(module.app,host='127.0.0.1',port=1420,log_level='warning',access_log=False))
print('Owned application QA server: http://127.0.0.1:1420 ; synthetic provider; private user data not read.',flush=True)
server.run(sockets=[sock])
