import time
import pytest
import srt
from fastapi.testclient import TestClient
from backend.transcript import normalize, render_srt, EmptyTranscript
from backend.app import app
import importlib

@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    module = importlib.import_module('backend.app')
    monkeypatch.setattr(module, 'DATA', tmp_path)
    monkeypatch.setattr(module, 'jobs', {})

def test_native_timestamps_roundtrip_and_source():
    raw=[{'offset':20,'output':[{'text':'你好。','timestamps':[
        {'token':'你','start_time':.2,'end_time':.4,'score':.9},
        {'token':'好','start_time':.5,'end_time':.7,'score':.8},
        {'token':'。','start_time':.8,'end_time':.9,'score':0}]}]}]
    transcript=normalize(raw,25,{'provider':'nano'})
    assert transcript['segments'][0]['start']==20.2
    assert transcript['segments'][0]['end']==20.9
    cues=list(srt.parse(render_srt(transcript)))
    assert cues[0].start.total_seconds()==20.2
    assert cues[0].content=='你好。'
    assert transcript['timestamp_source']=='nano-native-ctc-forced-alignment'
    assert transcript['timestamps']==transcript['words']

def test_missing_timestamps_do_not_invent_subtitles():
    transcript=normalize([{'offset':0,'output':[{'text':'你好'}]}],5,{'provider':'sensevoice'})
    assert transcript['text']=='你好' and not transcript['segments']
    with pytest.raises(ValueError): render_srt(transcript)

def test_empty_or_mismatched_transcript_stops_export():
    with pytest.raises(EmptyTranscript): normalize([{'offset':0,'output':[{'text':''}]}],5,{})
    with pytest.raises(ValueError): normalize([{'offset':0,'output':[{'text':'你好','timestamps':[{'token':'错','start_time':1,'end_time':2}]}]}],5,{})

def test_invalid_and_empty_files_rejected():
    with TestClient(app) as client:
        assert client.post('/api/jobs',files={'file':('bad.txt',b'bad')}).status_code==400
        assert client.post('/api/jobs',files={'file':('empty.wav',b'')}).status_code==400
        assert client.post('/api/jobs',files={'file':('x.wav',b'x')},headers={'Origin':'https://example.com'}).status_code==403

def test_corrupt_media_fails_and_exports_unavailable():
    with TestClient(app) as client:
        response=client.post('/api/jobs',files={'file':('corrupt.wav',b'not audio')})
        assert response.status_code==200
        identifier=response.json()['id']
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            job=client.get(f'/api/jobs/{identifier}').json()
            if job['state']=='failed':break
            time.sleep(.05)
        assert job['state']=='failed' and job['exports']==[]
        assert client.get(f'/api/jobs/{identifier}/export/txt').status_code==409

def test_restart_marks_interrupted_job_failed():
    module = importlib.import_module('backend.app')
    import json
    with module.db() as con:
        con.execute('INSERT INTO jobs VALUES (?,?)',('interrupted',json.dumps({'id':'interrupted','state':'running','exports':[]})))
    with TestClient(app) as client:
        job=client.get('/api/jobs/interrupted').json()
        assert job['state']=='failed' and job['exports']==[]
        assert client.get('/api/jobs/interrupted/export/txt').status_code==409

def test_missing_runtime_paths_are_not_reported_ready(tmp_path,monkeypatch):
    module=importlib.import_module('backend.config')
    monkeypatch.setattr(module,'ROOT',tmp_path)
    (tmp_path/'.local-runtime.json').write_text('{}',encoding='utf-8')
    with pytest.raises(RuntimeError,match='asr_python'): module.runtime_config()
