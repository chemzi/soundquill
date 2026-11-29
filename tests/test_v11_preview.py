"""Synthetic checkpoints and mocked local workflows; no ASR or external requests."""
import copy,json,time
from pathlib import Path
import pytest
from backend import incremental_transcript as incremental
from backend import asr_pause_boundary as boundary
from backend.asr_checkpoint import ChunkStore,atomic_json,file_sha
from backend.asr_worker import REVIEWED_ALIGNMENT
from backend.analysis_workflow import opening_compatible
from backend.transcript import normalize
from test_analysis_workflow import workflow,analysis,value,settled

RATE=16000
ENGINE={'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}

def output(text,duration=1):
    return [{'text':text,'timestamps':[{'token':c,'start_time':i*duration/len(text),'end_time':(i+1)*duration/len(text)} for i,c in enumerate(text)]}]

def checkpoint(tmp_path,texts=('开头。','后续。','尾部。'),pause=True):
    frames=42*RATE
    plan=boundary.plan_frames(frames,[(17*RATE,19*RATE)])
    descriptor={'sample_rate':RATE,'channels':1,'frames':frames,'chunk_frames':20*RATE,'provider':'nano',
        'audio_sha256':'synthetic-audio','input_preparation':{'source_sha256':'synthetic-source'},'alignment_code_sha256':REVIEWED_ALIGNMENT}
    if pause:descriptor['input_boundary']={'settings':copy.deepcopy(boundary.SETTINGS),'plan':plan,'code_sha256':file_sha(boundary.__file__)}
    else:plan=[{'begin_frame':i*20*RATE,'end_frame':min((i+1)*20*RATE,frames)} for i in range(3)]
    store=ChunkStore(tmp_path,descriptor);attempt='a'*32
    atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':attempt})
    atomic_json(tmp_path/'asr_progress.json',{'attempt_id':attempt,'checkpoint_signature':store.signature,'completed_chunks':2})
    for index,(window,text) in enumerate(zip(plan,texts)):
        begin=window['begin_frame'];count=window['end_frame']-begin
        store.save(index,begin,count,RATE,output(text,min(count/RATE,1)))
    job={'state':'running','asr_attempt_id':attempt,'input_preparation':{'audio_sha256':'synthetic-audio','frames':frames,'source_sha256':'synthetic-source'}}
    return job,store,plan

@pytest.mark.parametrize('pause',[False,True])
def test_stable_snapshots_read_actual_windows_and_never_duplicate_text(tmp_path,pause):
    job,store,plan=checkpoint(tmp_path,pause=pause)
    before={p:p.read_bytes() for p in tmp_path.rglob('*.json')}
    first=incremental.snapshot(job,tmp_path);again=incremental.snapshot(job,tmp_path)
    assert first==again and first['text']=='开头。后续。' and first['stable_char_count']==6
    assert first['completed_chunks']==2 and first['total_chunks']==3 and not first['finishing']
    assert first['analysis_source_status']=='ready' and first['segments'][1]['start']==plan[1]['begin_frame']/RATE
    assert first['transcript']['tokens'][3]['start']==plan[1]['begin_frame']/RATE
    assert before=={p:p.read_bytes() for p in tmp_path.rglob('*.json')}
    (store.root/'chunk-000001.json').unlink()
    partial=incremental.snapshot(job,tmp_path)
    assert partial['text']=='开头。' and partial['completed_chunks']==1 and partial['revision']!=first['revision']

def test_frozen_reader_binds_shipped_worker_helper_not_archived_module_filename(tmp_path,monkeypatch):
    job,_,_=checkpoint(tmp_path);helper=tmp_path/'workers'/'asr_pause_boundary.py';helper.parent.mkdir()
    helper.write_bytes(Path(boundary.__file__).read_bytes())
    monkeypatch.setattr(incremental,'ASR_WORKER',helper.with_name('asr_worker.py'))
    monkeypatch.setattr(boundary,'__file__',str(tmp_path/'archive-only'/'asr_pause_boundary.pyc'))
    assert incremental.snapshot(job,tmp_path)['stable_char_count']==6
    helper.unlink();assert incremental.snapshot(job,tmp_path)['revision'] is None

@pytest.mark.parametrize('invalid',['gap','overlap','tail','index','bool','oversized','settings','code','empty'])
def test_pause_plan_invalid_geometry_or_identity_cannot_publish_text(tmp_path,invalid):
    job,store,plan=checkpoint(tmp_path)
    descriptor=copy.deepcopy(store.descriptor);data=descriptor['input_boundary']
    if invalid=='gap':data['plan'][1]['begin_frame']+=1
    elif invalid=='overlap':data['plan'][1]['begin_frame']-=1
    elif invalid=='tail':data['plan'][-1]['end_frame']-=1
    elif invalid=='index':data['plan'][1]['index']=7
    elif invalid=='bool':data['plan'][0]['index']=False
    elif invalid=='oversized':data['plan'][0]['end_frame']=20*RATE+1;data['plan'][1]['begin_frame']=20*RATE+1
    elif invalid=='settings':data['settings']['lookback_frames']+=1
    elif invalid=='code':data['code_sha256']='0'*64
    elif invalid=='empty':data.clear()
    bad=ChunkStore(tmp_path,descriptor)
    atomic_json(tmp_path/'asr_progress.json',{'attempt_id':job['asr_attempt_id'],'checkpoint_signature':bad.signature,'completed_chunks':2})
    for index,window in enumerate(plan):bad.save(index,window['begin_frame'],window['end_frame']-window['begin_frame'],RATE,output('合成。'))
    result=incremental.snapshot(job,tmp_path)
    assert result['text']=='' and result['revision'] is None

def test_normalization_failure_preserves_verified_raw_text_and_count(tmp_path,monkeypatch):
    job,_,_=checkpoint(tmp_path,texts=('甲'*1000,'继续。','尾部。'))
    monkeypatch.setattr(incremental,'normalize',lambda *args:(_ for _ in ()).throw(ValueError('synthetic layout failure')))
    result=incremental.snapshot(job,tmp_path)
    assert result['text']=='甲'*1000+'继续。' and result['stable_char_count']==1003 and result['revision']
    assert result['analysis_source_status']=='unavailable' and result['analysis_source_reason']=='reliable_sources_unavailable'
    assert result['segments']==[] and result['transcript'] is None and incremental.opening_snapshot(result) is None

def test_display_segmentation_does_not_change_raw_revision(tmp_path,monkeypatch):
    job,_,_=checkpoint(tmp_path);first=incremental.snapshot(job,tmp_path)
    original=incremental.normalize
    def different(*args):
        result=original(*args);result['segments']=[];return result
    monkeypatch.setattr(incremental,'normalize',different)
    second=incremental.snapshot(job,tmp_path)
    assert first['revision']==second['revision'] and first['text']==second['text'] and first['stable_char_count']==second['stable_char_count']

def test_cancel_during_validation_and_exit_guard_never_publish_stable_text(tmp_path,monkeypatch):
    job,_,_=checkpoint(tmp_path);original=incremental.normalize
    def cancel(*args):
        atomic_json(tmp_path/'asr_cancel.json',{'attempt_id':job['asr_attempt_id']});return original(*args)
    monkeypatch.setattr(incremental,'normalize',cancel)
    result=incremental.snapshot(job,tmp_path)
    assert result['cancelled'] and not result['stable'] and not result['text']
    assert incremental.snapshot({**job,'asr_exit_guard_pending':True},tmp_path)['stable'] is False

@pytest.mark.parametrize('change',['attempt','checkpoint'])
def test_identity_replaced_during_snapshot_cannot_publish_old_text(tmp_path,monkeypatch,change):
    job,_,_=checkpoint(tmp_path);original=incremental.normalize
    def replace(*args):
        atomic_json(tmp_path/('asr_attempt.json' if change=='attempt' else 'asr_checkpoint_current.json'),
                    {'attempt_id':'b'*32} if change=='attempt' else {'signature':'0'*64})
        return original(*args)
    monkeypatch.setattr(incremental,'normalize',replace)
    result=incremental.snapshot(job,tmp_path)
    assert result['revision'] is None and not result['text'] and result['stable_char_count']==0

def test_real_unsplittable_token_retains_raw_text_without_fabricating_sources(tmp_path):
    job,store,plan=checkpoint(tmp_path)
    store.save(0,0,plan[0]['end_frame'],RATE,[{'text':'1'*200,'timestamps':[{'token':'1'*200,'start_time':0.,'end_time':1.}]}])
    result=incremental.snapshot(job,tmp_path)
    assert result['text']=='1'*200+'后续。' and result['stable_char_count']==203
    assert result['analysis_source_status']=='unavailable' and result['transcript'] is None and result['segments']==[]

def test_opening_uses_existing_prefix_boundary_without_strong_punctuation():
    text='甲'*1200;chunk={'offset':0.,'duration':20.,'output':output(text,20)}
    transcript=normalize([chunk],40.,ENGINE)
    snapshot={**value(text),'transcript':transcript};opening=incremental.opening_snapshot(snapshot)
    assert 1000<=opening['stable_char_count']<1160 and opening['transcript']['text']==text[:opening['stable_char_count']]
    selected=opening['transcript']['segments'];assert selected==transcript['segments'][:len(selected)]
    end=selected[-1]['token_end'];assert opening['transcript']['tokens']==transcript['tokens'][:end]
    assert opening['provisional_scope'] and opening_compatible(opening['transcript'],snapshot)

def test_opening_prefers_strong_boundary_when_already_available():
    transcript={'duration':40.,'text':'甲'*1000+'乙。尾部', 'segments':[
        {'text':'甲'*1000,'start':0.,'end':10.},{'text':'乙。','start':10.,'end':20.},{'text':'尾部','start':20.,'end':30.}]}
    opening=incremental.opening_snapshot({**value(transcript['text']),'transcript':transcript})
    assert opening['transcript']['text']=='甲'*1000+'乙。' and len(opening['transcript']['segments'])==2

def test_unfinished_canonical_tail_waits_without_consuming_opening_and_append_is_compatible():
    first={'offset':0.,'duration':20.,'output':output('甲'*1000,20)}
    initial=normalize([first],60.,ENGINE)
    before={**value(initial['text']),'transcript':initial}
    assert incremental.opening_snapshot(before) is None
    second={'offset':20.,'duration':20.,'output':output('乙'*200,20)}
    appended=normalize([first,second],60.,ENGINE)
    current={**value(appended['text']),'transcript':appended};opening=incremental.opening_snapshot(current)
    assert opening and 1000<=opening['stable_char_count']<=1160
    third={'offset':40.,'duration':20.,'output':output('丙'*200,20)}
    later={**value('甲'*1000+'乙'*200+'丙'*200),'transcript':normalize([first,second,third],60.,ENGINE)}
    assert opening_compatible(opening['transcript'],later)

def test_strong_sentence_at_last_cue_can_grow_with_next_chunk_closing_quote():
    first={'offset':0.,'duration':20.,'output':output('甲'*999+'。',20)}
    initial=normalize([first],60.,ENGINE);before={**value(initial['text']),'transcript':initial}
    assert initial['segments'][-1]['text'].endswith('。') and incremental.opening_snapshot(before) is None
    second={'offset':20.,'duration':20.,'output':output('”'+'乙'*200+'。',20)}
    appended=normalize([first,second],60.,ENGINE)
    assert appended['segments'][len(initial['segments'])-1]['text']==initial['segments'][-1]['text']+'”'
    current={**value(appended['text']),'transcript':appended};opening=incremental.opening_snapshot(current)
    assert opening and opening['transcript']['text']=='甲'*999+'。”'
    third={'offset':40.,'duration':20.,'output':output('后续。',20)}
    later={**value(appended['text']+'后续。'),'transcript':normalize([first,second,third],60.,ENGINE)}
    assert opening_compatible(opening['transcript'],later)

def append_tail(current):
    result=copy.deepcopy(current);transcript=result['transcript'];transcript['duration']=40
    transcript['engine']={'changed':'metadata only'};transcript['text']+='尾部。'
    transcript['segments'].append({'text':'尾部。','start':20.,'end':40.})
    result.update(stable_char_count=incremental.character_count(transcript['text']),revision=incremental.digest(transcript),segments=transcript['segments'])
    return result

def test_append_and_metadata_growth_preserve_completed_opening(workflow):
    w,_,identifier,current,calls,payload,*_=workflow
    current[0]=value('甲'*1000+'。');w.arm(identifier,payload(detail_level='long'));settled(w,identifier,'opening')
    original=w.read(identifier)['phases']['opening']['result'];current[0]=append_tail(current[0]);w.tick(identifier)
    assert w.read(identifier)['phases']['opening']['result']==original and calls==['opening']
    assert w.load(identifier)['request']['detail_level']=='long'

@pytest.mark.parametrize('change',['text','time','id','token'])
def test_prefix_changes_hide_completed_opening_without_get_writes_and_full_still_runs(workflow,change):
    w,module,identifier,current,calls,payload,complete,*_=workflow
    current[0]=value('甲'*1000+'。')
    if change=='token':current[0]['transcript']['tokens']=[{'text':'甲','start':0.,'end':1.}]
    w.arm(identifier,payload());settled(w,identifier,'opening')
    changed=copy.deepcopy(current[0]);source=changed['transcript']
    if change=='text':source['segments'][0]['text']='乙'+source['segments'][0]['text'][1:];source['text']='乙'+source['text'][1:]
    elif change=='time':source['segments'][0]['end']=19.
    elif change=='id':source['segments'].insert(0,{'text':'新增。','start':0.,'end':.1});source['segments'][1]['start']=.1;source['text']='新增。'+source['text']
    else:source['tokens'][0]['end']=1.1
    current[0]=changed;before=w.load(identifier)
    public=w.read(identifier)['phases']['opening']
    assert public['result'] is None and public['source_expired'] and w.load(identifier)==before
    w.tick(identifier);entry=w.load(identifier)['phases']['opening']
    assert entry['state']=='superseded' and entry['reserved'] and entry['source_expired'] and calls==['opening']
    complete('完整全文。');w.tick(identifier);settled(w,identifier)
    assert calls==['opening','full'] and w.read(identifier)['phases']['full']['result']['source_complete']

def test_revised_running_opening_cannot_commit_even_if_provider_ignores_cancel(workflow):
    w,_,identifier,current,calls,payload,complete,release,entered,_,late=workflow
    release.clear();late[0]=True;current[0]=value('甲'*1000+'。');w.arm(identifier,payload());assert entered.wait(2)
    current[0]=value('乙'*1000+'。');w.tick(identifier)
    release.set();time.sleep(.05);entry=w.read(identifier)['phases']['opening']
    assert entry['source_expired'] and entry['reserved'] and entry['result'] is None and calls==['opening']
    w.tick(identifier);assert calls==['opening']
    complete('最终全文。');w.tick(identifier);settled(w,identifier);assert calls==['opening','full']

def test_revised_queued_opening_never_reaches_provider_and_is_not_reserved_again(workflow):
    w,_,identifier,current,calls,payload,*_=workflow
    reserved_slots = 0
    while w.slots.acquire(blocking=False):
        reserved_slots += 1
    try:
        current[0]=value('甲'*1000+'。');w.arm(identifier,payload())
        assert w.load(identifier)['phases']['opening']['state']=='queued'
        current[0]=value('乙'*1000+'。');w.tick(identifier)
        entry=w.load(identifier)['phases']['opening']
        assert entry['source_expired'] and entry['reserved'] and entry['state']=='superseded'
    finally:
        for _ in range(reserved_slots):
            w.slots.release()
    time.sleep(.03);w.tick(identifier);assert calls==[]

def test_arm_detail_snapshot_is_validated_and_sent_to_both_phases(workflow,monkeypatch):
    w,_,identifier,current,calls,payload,complete,*_=workflow;captured=[];factory=w.analysis.provider_factory
    def provider():
        result=factory();generate=result.generate_stream
        def capture(messages,*args):captured.append(json.loads(messages[1]['content']));return generate(messages,*args)
        result.generate_stream=capture;return result
    monkeypatch.setattr(w.analysis,'provider_factory',provider)
    current[0]=value('甲'*1000+'。');intent=payload(detail_level='short');w.arm(identifier,intent);settled(w,identifier,'opening')
    intent['detail_level']='long';complete('最终全文。');w.tick(identifier);settled(w,identifier)
    assert [p['detail_level'] for p in captured]==['short','short'] and calls==['opening','full']
    assert w.load(identifier)['request']['detail_level']=='short'

@pytest.mark.parametrize('detail',[None,'invalid',1,True])
def test_invalid_arm_detail_level_never_calls_provider(workflow,detail):
    from fastapi import HTTPException
    w,_,identifier,_,calls,payload,*_=workflow
    with pytest.raises(HTTPException) as error:w.arm(identifier,payload(detail_level=detail))
    assert error.value.status_code==400 and calls==[]

def test_historical_arm_without_detail_remains_idempotent_without_rewriting_it(workflow):
    w,_,identifier,_,calls,payload,*_=workflow;intent=payload();w.arm(identifier,intent)
    legacy=w.load(identifier);legacy['request'].pop('detail_level');w.save(legacy)
    w.arm(identifier,intent)
    assert w.load(identifier)==legacy and calls==[]
