import importlib
import json
import shutil
import subprocess
import sys
import threading
import time
import pytest
import srt
from fastapi.testclient import TestClient
from backend.transcript import normalize, render_srt, EmptyTranscript
from backend.app import app

ORIGIN = 'http://127.0.0.1:8765'
ENGINE = {'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}

@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    module = importlib.import_module('backend.app')
    monkeypatch.setattr(module, 'DATA', tmp_path)
    monkeypatch.setattr(module, 'jobs', {})
    config = tmp_path / 'runtime.json'
    config.write_text(json.dumps({'asr_python':sys.executable,'nano_model':str(tmp_path),'nano_code':str(tmp_path)}))
    monkeypatch.setenv('SOUNDQUILL_CONFIG_PATH',str(config))

def authorize(client):
    response=client.post('/api/session',headers={'Origin':ORIGIN,'X-SoundQuill-Bootstrap':'1'})
    assert response.status_code==200
    capability=response.json()['capability']
    client.headers['X-SoundQuill-Session']=capability
    return capability

def chunk(offset=0,duration=5,text='你好。',times=None):
    if times is None:
        times=[{'token':'你','start_time':.2,'end_time':.4},
               {'token':'好','start_time':.5,'end_time':.7},
               {'token':'。','start_time':.8,'end_time':.9}]
    return {'offset':offset,'duration':duration,'output':[{'text':text,'timestamps':times}]}

def wait_job(client, identifier):
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        job=client.get(f'/api/jobs/{identifier}').json()
        if job['state'] in ('failed','cancelled','completed'):return job
        time.sleep(.03)
    raise AssertionError('Job failed to finish within 10s')

def test_timestamps_roundtrip_and_provider_source():
    transcript=normalize([chunk(20)],25,ENGINE)
    cue=list(srt.parse(render_srt(transcript)))[0]
    assert cue.start.total_seconds()==20.2 and cue.end.total_seconds()==20.9 and cue.content=='你好。'
    assert transcript['timestamp_source']=='nano-local-ctc-forced-alignment'
    assert transcript['tokens']==transcript['words']==transcript['timestamps']
    assert transcript['timing_granularity']=='ctc_token'
    other=normalize([chunk()],5,{'provider':'sensevoice','timing':{'unit':'seconds','source':'unverified'}})
    assert other['timestamp_source']=='engine-returned-timestamps'

def test_missing_timestamps_or_units_never_invent_subtitles():
    for raw,engine in [(chunk(times=[]),ENGINE),(chunk(),{'provider':'sensevoice'})]:
        transcript=normalize([raw],5,engine)
        assert transcript['text']=='你好。' and not transcript['segments']
        with pytest.raises(ValueError):render_srt(transcript)

def test_empty_or_mismatched_transcript_stops_export():
    with pytest.raises(EmptyTranscript):normalize([chunk(text='',times=[])],5,ENGINE)
    with pytest.raises(ValueError,match='不一致'):normalize([chunk(text='别的文字')],5,ENGINE)

def test_local_chunk_bounds_and_global_order_rejected():
    invalid=chunk(0,20,'你',[{'token':'你','start_time':21,'end_time':22}])
    with pytest.raises(ValueError,match='越界'):normalize([invalid,chunk(20,20)],40,ENGINE)
    split=chunk(text='你',times=[{'token':'你','start_time':2,'end_time':3}])
    split['output'].append({'text':'好','timestamps':[{'token':'好','start_time':1,'end_time':2}]})
    with pytest.raises(ValueError,match='顺序'):normalize([split],5,ENGINE)
    with pytest.raises(ValueError,match='分片'):normalize([chunk(20,20),chunk(0,20)],40,ENGINE)
    with pytest.raises(ValueError,match='分片'):normalize([chunk(0,20),chunk(19,20)],40,ENGINE)

def test_host_origin_and_session_boundary():
    with TestClient(app,base_url=ORIGIN) as client:
        assert client.get('/api/health',headers={'Host':'rebind.example'}).status_code==400
        assert client.get('/api/jobs').status_code==401
        assert client.post('/api/session',headers={'X-SoundQuill-Bootstrap':'1'}).status_code==403
        assert client.post('/api/session',headers={'Origin':ORIGIN}).status_code==403
        capability=authorize(client)
        expired=client.get('/api/jobs',headers={'Origin':'http://127.0.0.1:1420','X-SoundQuill-Session':'expired'})
        assert expired.status_code==401 and expired.headers['Access-Control-Allow-Origin']=='http://127.0.0.1:1420'
        assert client.get('/api/jobs').status_code==200
        assert client.get('/api/jobs',headers={'Host':'rebind.example'}).status_code==400
        assert client.get('/api/jobs',headers={'Origin':'https://example.com'}).status_code==403
        assert client.get('/api/jobs',headers=[('X-SoundQuill-Session',capability),('X-SoundQuill-Session',capability)]).status_code==401
        assert client.get('/api/jobs',params={'cap':capability}).status_code==401
        assert client.options('/api/jobs',headers={'Origin':ORIGIN,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'x-soundquill-session'}).status_code==200

def test_authenticated_media_range_export_and_query_scope(tmp_path):
    module=importlib.import_module('backend.app')
    identifier='a'*32
    folder=tmp_path/identifier
    folder.mkdir()
    (folder/'input.wav').write_bytes(b'0123456789')
    (folder/'transcript.txt').write_text('你好',encoding='utf-8')
    with TestClient(app,base_url=ORIGIN) as client:
        capability=authorize(client)
        with module.db() as con:
            con.execute('INSERT INTO jobs VALUES (?,?)',(identifier,json.dumps({'id':identifier,'extension':'.wav','state':'completed','exports':['txt']})))
        url=f'/api/jobs/{identifier}/media'
        response=client.get(url,headers={'Range':'bytes=2-5'})
        assert response.status_code==206 and response.content==b'2345'
        assert client.get(f'/api/jobs/{identifier}/export/txt').text=='你好'
        client.headers.pop('X-SoundQuill-Session')
        assert client.get(url).status_code==401
        assert client.get(url,params={'cap':capability}).status_code==200
        assert client.get(url,params=[('cap',capability),('cap',capability)]).status_code==401
        assert client.get(f'/api/jobs/{identifier}',params={'cap':capability}).status_code==401
        assert client.get(f'/api/jobs/{identifier}/export/txt',params={'cap':capability}).status_code==200

def test_invalid_empty_and_corrupt_files_real_probe(monkeypatch):
    module=importlib.import_module('backend.app')
    assert shutil.which('ffprobe'), 'This integration test requires the existing ffprobe.'
    original=module.subprocess.Popen
    commands=[]
    def record(command,**kwargs):
        commands.append(command)
        return original(command,**kwargs)
    monkeypatch.setattr(module.subprocess,'Popen',record)
    with TestClient(app,base_url=ORIGIN) as client:
        authorize(client)
        assert client.post('/api/jobs',files={'file':('bad.txt',b'bad')}).status_code==400
        assert client.post('/api/jobs',files={'file':('empty.wav',b'')}).status_code==400
        response=client.post('/api/jobs',files={'file':('corrupt.wav',b'not audio')})
        identifier=response.json()['id']
        job=wait_job(client,identifier)
        assert job['state']=='failed' and job['exports']==[]
        assert job['error']=='文件损坏或格式无法解析。'
        assert len(commands)==1 and 'ffprobe' in commands[0][0]
        assert client.get(f'/api/jobs/{identifier}/export/txt').status_code==409

def test_cancelled_queue_never_probes(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    event=threading.Event();event.set()
    job={'id':'queued','state':'queued','stage':'queued','exports':[], 'cancel_event':event,'lock':threading.Lock(),'folder':tmp_path,'process':None}
    def forbidden():raise AssertionError('Cancelled job accessed runtime config')
    monkeypatch.setattr(module,'runtime_config',forbidden)
    module.process_job(job)
    assert job['state']=='cancelled' and not (tmp_path/'probing.log').exists()

@pytest.mark.parametrize('stop_method',['cancel','shutdown'])
def test_owned_probe_child_exits_before_terminal_state(tmp_path,monkeypatch,stop_method):
    module=importlib.import_module('backend.app')
    original=module.subprocess.Popen
    children=[]
    def slow_probe(command,**kwargs):
        assert 'ffprobe' in command[0]
        child=original([sys.executable,'-B','-c','import time; time.sleep(30)'],**kwargs)
        children.append(child)
        return child
    monkeypatch.setattr(module.subprocess,'Popen',slow_probe)
    with TestClient(app,base_url=ORIGIN) as client:
        authorize(client)
        identifier=client.post('/api/jobs',files={'file':('fixture.wav',b'probe fixture')}).json()['id']
        deadline=time.monotonic()+5
        while not children and time.monotonic()<deadline:time.sleep(.02)
        assert children and children[0].poll() is None
        if stop_method=='cancel':
            client.post(f'/api/jobs/{identifier}/cancel').raise_for_status()
            assert wait_job(client,identifier)['state']=='cancelled'
            assert children[0].poll() is not None
    assert children[0].poll() is not None
    job=module.jobs[identifier]
    job['thread'].join(timeout=1)
    assert not job['thread'].is_alive() and job['process'] is None and job['state']=='cancelled'

def test_missing_runtime_paths_are_not_reported_ready(tmp_path):
    module=importlib.import_module('backend.config')
    module.runtime_config_path().write_text('{}',encoding='utf-8')
    with pytest.raises(RuntimeError,match='本地 Python未找到'):module.runtime_config()

def test_changed_alignment_source_cannot_reuse_old_units(tmp_path):
    from backend.asr_worker import check_alignment_source
    (tmp_path/'model.py').write_text('unreviewed adapter',encoding='utf-8')
    with pytest.raises(RuntimeError,match='源码已变化'):
        check_alignment_source({'nano_code':str(tmp_path)})
