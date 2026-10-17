"""Synthetic subtitle/text ingestion and full-source analysis, never media or ASR."""
import copy,hashlib,json,time
import pytest
from backend.text_import import parse_source
from backend.long_analysis import original_sources
from test_analysis import analysis,session,submit,wait

def srt_text(count):
    def stamp(seconds):return f'00:{seconds//60:02d}:{seconds%60:02d},000'
    return '\n\n'.join(f'{i+1}\n{stamp(i*2)} --> {stamp(i*2+1)}\n完整来源第{i+1}条。' for i in range(count))+'\n'

def test_srt_keeps_real_times_and_all_cues_while_plain_text_never_invents_timestamps():
    value=parse_source({'format':'srt','text':srt_text(601)})
    assert len(value['segments'])==601 and value['segments'][-1]['start']==1200
    plain=parse_source({'format':'plain','text':'  🧪罗马生态。\n\n第二段。'})
    assert plain['text']=='  🧪罗马生态。\n\n第二段。'
    assert all(s['start'] is None and s['end'] is None for s in plain['segments'])
    assert original_sources(plain)['seg000001']['start'] is None
    bad=copy.deepcopy(plain);bad['segments'][0]['start']=0
    with pytest.raises(ValueError):original_sources(bad)
    with pytest.raises(ValueError):parse_source({'format':'srt','text':srt_text(1)+'\n2\n00:00:02,000 -->\n截断的第二段'})

def test_import_source_route_does_not_extract_audio_or_touch_asr_even_with_an_existing_gate(analysis,monkeypatch):
    module,service,client,_,*_=analysis
    def forbidden(*a,**k):raise AssertionError('media/ASR must not run for imported text')
    monkeypatch.setattr(module,'process_job',forbidden);monkeypatch.setattr(module,'spawn',forbidden)
    monkeypatch.setattr(module,'prepare_audio',forbidden);monkeypatch.setattr(module,'asr_blocked',lambda:True)
    def no_engine():raise ValueError('synthetic engine configuration unavailable')
    monkeypatch.setattr(module,'runtime_config',no_engine)
    monkeypatch.setattr(module,'runtime_config_state',no_engine)
    assert client.get('/api/health').json()['ready'] is False
    before=dict(module.unconfirmed_asr)
    for kind,text in [('srt',srt_text(2)),('plain','原始文字，没有时间。')]:
        response=client.post('/api/jobs/import-transcript',json={'format':kind,'text':text,'name':'same-name'})
        assert response.status_code==200;job=response.json()
        assert job['state']=='completed' and job['provider']=='imported-source' and job['input_source']['kind']=='text'
        assert 'asr_attempt_id' not in job and job['id'] not in module.jobs
        folder=module.project_folder(job)
        assert (folder/'source.original').read_bytes()==text.encode()
        assert not (folder/'audio.wav').exists() and not list(folder.glob('asr*'))
    assert module.unconfirmed_asr==before

def test_601_cues_cover_the_whole_ai_input_and_bind_new_same_name_imports_to_new_source_hashes(analysis,monkeypatch):
    module,service,client,*_=analysis
    assert client.post('/api/settings/analysis',json={'base_url':'https://example.invalid/v1','model':'import-mock','api_key':'SYNTHETIC-ONLY','allow_text_upload':True}).status_code==200
    seen=[];fingerprint=service.configuration()['destination_fingerprint']
    class Provider:
        fingerprint=''
        def __init__(self):self.fingerprint=fingerprint
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):
            payload=json.loads(messages[1]['content']);assert '概述' in payload['question']
            sources=payload['sources'];seen.extend(sources);delta('{"points":')
            return {'points':[{'claim':'# 概述\n\n全部来源已提供，结论需核对。','citations':[{'segment_id':sources[-1]['id'],'quote':sources[-1]['text']}]}],'uncertainty':'合成结果'}
    monkeypatch.setattr(service,'provider_factory',Provider)
    imported=client.post('/api/jobs/import-transcript',json={'format':'srt','text':srt_text(601),'name':'subtitle.srt'}).json();identifier=imported['id']
    folder=module.project_folder(imported);original=hashlib.sha256((folder/'source.original').read_bytes()).hexdigest()
    response=client.post(f'/api/jobs/{identifier}/analysis-workflow',json={'request_id':'import-601','attempt_id':None,'destination_fingerprint':fingerprint,'allow_text_upload':True})
    assert response.status_code==200
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        workflow=client.get(f'/api/jobs/{identifier}/analysis-workflow').json()
        if workflow['state']!='armed':break
        time.sleep(.02)
    result=workflow['phases']['full']['result'];assert result is not None
    assert workflow['phases']['opening']['state']=='skipped'
    assert len(seen)==601 and seen[-1]['id']=='seg000601' and '第601条' in seen[-1]['text']
    assert result['coverage']['included_segments']==result['coverage']['total_segments']==601
    assert result['points'][0]['citations'][0]['start']==1200
    assert hashlib.sha256((folder/'source.original').read_bytes()).hexdigest()==original
    other=client.post('/api/jobs/import-transcript',json={'format':'srt','text':srt_text(1),'name':'subtitle.srt'}).json()
    assert other['id']!=identifier and other['input_source']['sha256']!=imported['input_source']['sha256']
    # Reuse the same actual workflow/validation path for untimed text, not invented media seconds.
    plain=client.post('/api/jobs/import-transcript',json={'format':'plain','text':'🧪原始第一行。\n完整尾段。','name':'notes.txt'}).json()
    assert client.post(f'/api/jobs/{plain["id"]}/analysis-workflow',json={'request_id':'plain-full','attempt_id':None,'destination_fingerprint':fingerprint,'allow_text_upload':True}).status_code==200
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        value=client.get(f'/api/jobs/{plain["id"]}/analysis-workflow').json()
        if value['state']!='armed':break
        time.sleep(.02)
    result=value['phases']['full']['result'];assert result is not None
    assert result['points'][0]['citations'][0]['start'] is None and result['points'][0]['citations'][0]['end'] is None
    assert result['coverage']['included_segments']==result['coverage']['total_segments']==2

def test_failed_retry_keeps_previous_complete_answer_and_original_exports(analysis,monkeypatch):
    module,service,client,ids,release,*_=analysis;release.set();sid=session(client,ids[0])
    first=submit(client,ids[0],sid).json();wait(service,first['generation_id'])
    before=service.generation(ids[0],first['generation_id']);assert before['state']=='completed'
    class Broken:
        model='synthetic-broken'
        def check_ready(self):pass
        def close(self):pass
        def generate_stream(self,messages,cancel,delta):delta('{"points":');raise ValueError('synthetic interrupted JSON')
    monkeypatch.setattr(service,'provider_factory',Broken)
    second=submit(client,ids[0],sid).json();wait(service,second['generation_id'])
    assert service.generation(ids[0],second['generation_id'])['state']=='failed'
    assert service.generation(ids[0],first['generation_id'])==before
    assert any(t['generation_id']==first['generation_id'] and t['result'] for t in client.get(f'/api/jobs/{ids[0]}/chat/sessions/{sid}/turns').json())
