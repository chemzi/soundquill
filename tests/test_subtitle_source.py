"""Local generated video + public synthetic captions; no model or private media."""
import hashlib
import json
import subprocess
import pytest
from backend.subtitle_source import assess,parse_vtt,discover,public_preview
from test_analysis import analysis

SRT='1\n00:00:00,000 --> 00:00:01,000\n公开合成：先保留来源。\n\n2\n00:00:01,000 --> 00:00:02,000\n再核对依据。\n'

def test_subtitle_checks_keep_ranges_without_claiming_semantic_accuracy():
    transcript,warnings,span=assess(SRT,'srt',2)
    assert not warnings and span==[0,2] and len(transcript['segments'])==2
    assert transcript['timestamp_source']=='supplied-subtitle'
    assert '尾部' in assess(SRT,'srt',120)[1][0]
    assert '超出' in assess(SRT.replace('00:00:02,000','00:02:02,000'),'srt',2)[1][0]
    assert '未知' in assess(SRT,'srt',0)[1][0]
    assert any('中间' in w for w in assess(SRT.replace('00:00:01,000 --> 00:00:02,000','00:01:00,000 --> 00:01:02,000'),'srt',62)[1])
    with pytest.raises(ValueError):assess(SRT+'\n3\n00:00:03,000 -->\n截断','srt',10)

def test_vtt_optional_ids_settings_and_truncated_tail():
    text='WEBVTT\n\nintro\n00:00.000 --> 00:01.200 align:start\n原句。\n\nNOTE note\n不作为正文\n\n00:01.200 --> 00:02.000\n第二句。'
    result=parse_vtt(text)
    assert [s['start'] for s in result['segments']]==[0,1.2]
    assert result['text']=='原句。\n第二句。'
    with pytest.raises(ValueError):parse_vtt(text+'\n\nbroken')

@pytest.fixture
def media(tmp_path):
    target=tmp_path/'public-synthetic.mp4'
    command=['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','color=c=green:s=320x180:r=10:d=2','-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(target)]
    subprocess.run(command,check=True,capture_output=True,timeout=30)
    return target

def test_real_ffmpeg_discovers_sidecar_and_embedded_without_asr(media,tmp_path):
    sidecar=media.with_suffix('.srt');sidecar.write_text(SRT,encoding='utf-8')
    value=discover(media,lambda name:name)
    assert value['candidates'][0]['usable'] and not value['candidates'][0]['warnings']
    assert 'transcript' not in public_preview(value)['candidates'][0]
    embedded=tmp_path/'embedded.mp4'
    subprocess.run(['ffmpeg','-v','error','-nostdin','-i',str(media),'-i',str(sidecar),'-map','0','-map','1','-c','copy','-c:s','mov_text','-metadata:s:s:0','language=zho',str(embedded)],check=True,capture_output=True,timeout=30)
    candidate=discover(embedded,lambda name:name)['candidates'][0]
    assert candidate['usable'] and candidate['language']=='zho' and candidate['segments']==2

@pytest.mark.parametrize('selection',['legacy-confirmed','use-subtitle'])
def test_actual_import_routes_require_selection_and_never_launch_asr(analysis,media,monkeypatch,selection):
    module,service,client,*_=analysis
    media.with_suffix('.srt').write_text(SRT,encoding='utf-8')
    def forbidden(*args,**kwargs):raise AssertionError('ASR/model may not run on subtitle path')
    monkeypatch.setattr(module,'require_asr',forbidden)
    monkeypatch.setattr(module,'process_job',forbidden)
    monkeypatch.setattr(service,'provider_factory',forbidden)
    before=hashlib.sha256(media.read_bytes()).hexdigest()
    preview=client.post('/api/media/subtitle-preview',json={'path':str(media)}).json()
    candidate=preview['candidates'][0]
    choice={'id':candidate['id'],'sha256':candidate['sha256'],'media_identity':preview['media_identity']}
    payload={'path':str(media),'subtitle':choice}
    assert client.post('/api/jobs/import-media',json=payload).status_code==400
    if selection=='legacy-confirmed':choice['confirmed']=True
    else:choice['selection']=selection
    response=client.post('/api/jobs/import-media',json=payload)
    assert response.status_code==200,response.text
    job=response.json();assert job['state']=='completed' and job['input_source']['kind']=='media-subtitle'
    assert job['input_source']['content_confirmed_by_user']==(selection=='legacy-confirmed')
    assert job['input_source']['selected_by_user'] is True
    assert job['provider']=='imported-source' and 'asr_attempt_id' not in job
    assert client.get(f'/api/jobs/{job["id"]}/media').status_code==200
    assert client.get(f'/api/jobs/{job["id"]}/export/srt').text.replace('\r\n','\n').strip()==SRT.strip()
    assert hashlib.sha256(media.read_bytes()).hexdigest()==before
    media.with_suffix('.srt').write_text(SRT.replace('依据','原文'),encoding='utf-8')
    assert client.post('/api/jobs/import-media',json=payload).status_code==400

def test_partial_captions_need_separate_warning_acknowledgement(analysis,media,monkeypatch):
    module,_,client,*_=analysis
    media.with_suffix('.srt').write_text(SRT.replace('00:00:02,000','00:02:02,000'),encoding='utf-8')
    value=client.post('/api/media/subtitle-preview',json={'path':str(media)}).json();candidate=value['candidates'][0]
    choice={**candidate,'confirmed':True,'media_identity':value['media_identity']}
    payload={'path':str(media),'subtitle':choice}
    assert client.post('/api/jobs/import-media',json=payload).status_code==400
    choice['accept_warnings']=True
    response=client.post('/api/jobs/import-media',json=payload)
    assert response.status_code==200 and response.json()['warnings']
