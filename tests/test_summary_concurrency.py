import importlib,json,sys,threading,time,uuid
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient

ORIGIN='http://127.0.0.1:8765'

@pytest.fixture
def summary_client(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'LOCAL_SUMMARY_ENABLED',True)  # inactive legacy regression only
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'jobs',{})
    class SlowReadRegistry(dict):
        def get(self,key,default=None):
            value=super().get(key,default)
            time.sleep(.15)  # expose the validation-to-registration window
            return value
    monkeypatch.setattr(module,'summary_runs',SlowReadRegistry())
    config=tmp_path/'runtime.json'
    config.write_text(json.dumps({'asr_python':sys.executable,'nano_model':str(tmp_path),'nano_code':str(tmp_path)}))
    monkeypatch.setenv('SOUNDQUILL_CONFIG_PATH',str(config))
    identifier=uuid.uuid4().hex;folder=tmp_path/identifier;folder.mkdir()
    transcript={'duration':2,'text':'项目下周开始。','segments':[{'text':'项目下周开始。','start':0,'end':2}]}
    (folder/'transcript.json').write_text(json.dumps(transcript,ensure_ascii=False),encoding='utf-8')
    module.save({'id':identifier,'state':'completed','transcript':transcript,'exports':['json'],'extension':'.wav'})
    started=threading.Event();release=threading.Event();calls=[]
    def controlled_process(run,command,stage,timeout,persist=None):
        calls.append(run);started.set();assert release.wait(4)
        result={'points':[{'claim':'下周开始','citations':[{'segment_id':'seg000001','quote':'下周开始','start':0,'end':2}]}]}
        (run['folder']/'summary.raw.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    monkeypatch.setattr(module,'run_process',controlled_process)
    with TestClient(module.app,base_url=ORIGIN) as client:
        response=client.post('/api/session',headers={'Origin':ORIGIN,'X-SoundQuill-Bootstrap':'1'})
        client.headers['X-SoundQuill-Session']=response.json()['capability']
        try:yield module,client,identifier,started,release,calls
        finally:
            release.set()
            for run in calls:
                if run.get('thread'):run['thread'].join(5)

def test_concurrent_summary_accepts_one_and_cancel_never_publishes(summary_client):
    module,client,identifier,started,release,calls=summary_client
    barrier=threading.Barrier(2)
    def request():
        barrier.wait();return client.post(f'/api/jobs/{identifier}/summary').status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(lambda _:request(),range(2)))
    assert sorted(statuses)==[200,409],statuses
    assert started.wait(2) and len(calls)==1
    assert client.post(f'/api/jobs/{identifier}/summary/cancel').status_code==200
    release.set();module.summary_runs[identifier]['thread'].join(5)
    state=client.get(f'/api/jobs/{identifier}').json()
    assert state['summary_status']=='cancelled' and state['summary'] is None
    assert client.get(f'/api/jobs/{identifier}/summary/export/json').status_code==409
    assert not (module.DATA/identifier/'summary.json').exists()

def test_completed_summary_can_export_and_regenerate(summary_client):
    module,client,identifier,started,release,calls=summary_client
    release.set()
    for _ in range(2):
        assert client.post(f'/api/jobs/{identifier}/summary').status_code==200
        module.summary_runs[identifier]['thread'].join(5)
        assert client.get(f'/api/jobs/{identifier}').json()['summary_status']=='completed'
        assert client.get(f'/api/jobs/{identifier}/summary/export/md').status_code==200
    assert len(calls)==2
