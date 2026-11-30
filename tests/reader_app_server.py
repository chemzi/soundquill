"""Owned application/browser QA server. Isolated data, fixed synthetic provider, no credentials."""
import os,sys,json,socket,time,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
evidence=Path(sys.argv[1]).resolve();evidence.mkdir(parents=True,exist_ok=True)
os.environ['SOUNDQUILL_DATA_DIR']=str(evidence/'data')
os.environ['SOUNDQUILL_MODELS_DIR']=str(evidence/'models')
os.environ['SOUNDQUILL_ENGINE_HINTS_HOME']=str(evidence/'engine-hints')
os.environ['USERPROFILE']=str(evidence/'profile')
os.environ['HOME']=str(evidence/'profile')
os.environ['MODELSCOPE_CACHE']=str(evidence/'modelscope-cache')
os.environ['HF_HUB_CACHE']=str(evidence/'huggingface-cache')
os.environ.pop('HUGGINGFACE_HUB_CACHE',None)
os.environ.pop('HF_HOME',None)
os.environ['SOUNDQUILL_CONFIG_PATH']=os.environ.get('SOUNDQUILL_QA_SENSEVOICE_CONFIG', str(evidence/'unconfigured-runtime.json'))
os.environ['SOUNDQUILL_ASR_TRIAL']='20261017'
# Bind first; never attach to or stop someone else's application.
port=int(sys.argv[2]) if len(sys.argv)>2 else 1420
sock=socket.socket();sock.bind(('127.0.0.1',port));sock.listen(128)
from backend import app as module
# Only this owned fixture server accepts its explicitly selected loopback origin.
module.ORIGINS.add('http://127.0.0.1:'+str(port))
if '--reader-134' in sys.argv:
    @module.app.post('/api/qa/processing')
    def seed_processing():
        from reader_134_browser_fixture import seed_processing_job
        return seed_processing_job(module)

    @module.app.post('/api/qa/asr-recovery')
    def seed_asr_recovery():
        from reader_134_browser_fixture import seed_asr_recovery_job
        return seed_asr_recovery_job(module)
if len(sys.argv)>3:
    from fastapi.staticfiles import StaticFiles
    module.app.router.routes[:]=[r for r in module.app.router.routes if getattr(r,'name',None)!='frontend']
    module.app.mount('/',StaticFiles(directory=Path(sys.argv[3]).resolve(),html=True),name='frontend')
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
provider_class=BrowserProvider
if '--reader-134' in sys.argv:
    from reader_134_browser_fixture import Reader134Provider,seed_projects
    provider_class=Reader134Provider
provider_class.fingerprint=hashlib.sha256(b'https://fixture.invalid/v1\nsynthetic-local').hexdigest()
module.analysis_service.provider_factory=provider_class
if '--reader-134' in sys.argv:
    module.analysis_service.provider_factory=lambda:provider_class(module.analysis_service.api_config)
if '--unconfigured' not in sys.argv:
    module.analysis_service.api_config=dict(base_url='https://fixture.invalid/v1',model='synthetic-local',api_key='synthetic-test-only')
    module.analysis_service.approved_destination=provider_class.fingerprint
if not (evidence/'project-id.txt').exists():
    if '--reader-134' in sys.argv:
        project_id=seed_projects(module)
    else:
        paragraphs=[]
        for i in range(8):
            paragraphs.append((f'第{i+1}主题：来源与条件。😀相同原句。相同原句。核对文字不是核实结论。只在来源支持的范围内判断。'+('这是公开编写的合成视频讲稿，用于验证连续阅读、等待、取消和历史恢复。讲者指出，例子有助于解释，但不能自动证明一般结论。'*25)))
        project_id=module.import_transcript(dict(format='plain',name='应用验收 · 合成讲稿.txt',text='\n\n'.join(paragraphs)))['id']
    (evidence/'project-id.txt').write_text(project_id)
import uvicorn
server=uvicorn.Server(uvicorn.Config(module.app,host='127.0.0.1',port=port,log_level='warning',access_log=False))
print(f'Owned application QA server: http://127.0.0.1:{port} ; synthetic provider; private user data not read.',flush=True)
server.run(sockets=[sock])
