"""Synthetic automatic-import tests. Never invoke media, models or a live server."""
import hashlib
import importlib
import json
import pytest
from fastapi.testclient import TestClient
from backend.import_detection import ImportDetectionError,inspect_text,prepare_transcript_import
from backend.text_import import parse_source

SRT='1\n00:00:01,000 --> 00:00:02,000\n第一句。\n\n2\n00:00:02,000 --> 00:00:03,200\n第二句。\n'
VTT='WEBVTT\n\n00:01.000 --> 00:02.000\n第一句。\n\n00:02.000 --> 00:03.200\n第二句。\n'

@pytest.mark.parametrize('kind,text',[('srt',SRT),('vtt',VTT)])
def test_real_existing_parser_compatibility(kind,text):
    result=prepare_transcript_import({'text':text,'format':'auto'},parse_source=parse_source)
    assert result['original_format']==kind and result['export_timestamps']
    assert result['transcript']['segments']==[{'text':'第一句。','start':1.0,'end':2.0},{'text':'第二句。','start':2.0,'end':3.2}]
    assert result['transcript']['original_input_sha256']==hashlib.sha256(text.encode()).hexdigest()

@pytest.mark.parametrize('text',[SRT.replace('00:00:01,000','00:60:01,000'),SRT.replace('00:00:01,000','00:00:02,000'),SRT+'\n3\n00:00:04,000 -->\n截断',VTT.replace('WEBVTT\n\n','WEBVTT\n')])
def test_invalid_cues_never_become_accepted_timestamps(text):
    with pytest.raises(ValueError):prepare_transcript_import({'text':text},parse_source=parse_source)

def test_ordinary_clocks_and_explicit_plain_are_untimed():
    text='2026-11-10\n12:30 开始，13:00 结束。'
    value=prepare_transcript_import({'text':text},parse_source=parse_source)
    assert value['original_format']=='plain' and all(s['start'] is None for s in value['transcript']['segments'])
    value=prepare_transcript_import({'text':SRT,'format':'plain'},parse_source=parse_source)
    assert value['transcript']['text']==SRT and not value['export_timestamps']

def test_overlaps_remain_compatible_with_existing_source_schema():
    text=SRT.replace('00:00:02,000 -->','00:00:01,500 -->')
    value=prepare_transcript_import({'text':text},parse_source=parse_source)
    assert value['transcript']['segments'][1]['start']==1.5 and value['transcript']['warnings']
    assert value['transcript']['source_type']=='srt-import'

@pytest.fixture
def isolated_api(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_DATA_DIR',str(tmp_path))
    monkeypatch.setenv('SOUNDQUILL_CONFIG_PATH',str(tmp_path/'missing-synthetic-runtime.json'))
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path)
    def forbidden(*args,**kwargs):raise AssertionError('ASR/model/process/config access is forbidden')
    for name in ('process_job','spawn','prepare_audio','require_asr','enqueue_media_job','runtime_config','runtime_config_state'):
        monkeypatch.setattr(module,name,forbidden)
    monkeypatch.setattr(module.analysis_service,'provider_factory',forbidden)
    with TestClient(module.app,base_url='http://127.0.0.1:8765') as client:
        cap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'}).json()['capability']
        client.headers['X-SoundQuill-Session']=cap
        yield module,client,tmp_path

@pytest.mark.parametrize('kind,text',[('srt',SRT),('vtt','\ufeff'+VTT.replace('\n','\r\n')),('plain','2026-11-10 12:30 普通文字。')])
def test_actual_text_api_adapts_and_preserves_original(isolated_api,kind,text):
    module,client,root=isolated_api
    response=client.post('/api/jobs/import-transcript',json={'format':'auto','text':text,'name':'合成来源','source_filename':'renamed.txt'})
    assert response.status_code==200,response.text
    job=response.json();folder=module.project_folder(job)
    assert job['input_source']['format']==kind and job['state']=='completed'
    assert (folder/'source.original').read_bytes()==text.encode()
    assert job['input_source']['sha256']==hashlib.sha256(text.encode()).hexdigest()
    assert ('srt' in job['exports'])==(kind!='plain') and ('vtt' in job['exports'])==(kind!='plain')
    assert job['id'] not in module.jobs and 'asr_attempt_id' not in job
    assert not list(folder.glob('asr*')) and not (folder/'audio.wav').exists()

@pytest.mark.parametrize('format',['srt','plain'])
def test_existing_explicit_modes_still_work(isolated_api,format):
    _,client,_=isolated_api
    response=client.post('/api/jobs/import-transcript',json={'format':format,'text':SRT})
    assert response.status_code==200,response.text
    assert response.json()['input_source']['format']==format

def test_rejected_input_creates_no_source_record(isolated_api):
    module,client,root=isolated_api
    before=set(root.iterdir())
    response=client.post('/api/jobs/import-transcript',json={'text':SRT+'\n3\n00:00:04,000 -->\n截断'})
    assert response.status_code==400
    assert set(root.iterdir())==before
    assert client.get('/api/jobs').json()==[]

def test_size_error_preserves_413_and_creates_no_record(isolated_api):
    _,client,_=isolated_api
    response=client.post('/api/jobs/import-transcript',json={'text':'a'*2_000_001})
    assert response.status_code==413
    assert client.get('/api/jobs').json()==[]

def test_unknown_format_requires_explicit_plain(isolated_api):
    _,client,_=isolated_api
    payload={'text':'[Script Info]\nTitle: Synthetic','source_filename':'captions.ass'}
    assert client.post('/api/jobs/import-transcript',json=payload).status_code==400
    payload['format']='plain'
    response=client.post('/api/jobs/import-transcript',json=payload)
    assert response.status_code==200 and response.json()['input_source']['format']=='plain'
