"""Synthetic PCM and mock worker checks; no media, model or GPU."""
import copy,hashlib,json,sys,types,wave
from pathlib import Path
import pytest
from backend import asr_pause_boundary as boundary
from backend import asr_checkpoint as cp

RATE=16000

@pytest.mark.parametrize('frames',[1,320000,480000,640000,13610325])
def test_plan_covers_every_original_frame_once_and_bounds_all_inputs(frames):
    plan=boundary.plan_frames(frames,[])
    assert plan[0]['begin_frame']==0 and plan[-1]['end_frame']==frames
    assert sum(w['end_frame']-w['begin_frame'] for w in plan)==frames
    assert all(0<w['end_frame']-w['begin_frame']<=320000 for w in plan)
    assert all(a['end_frame']==b['begin_frame'] for a,b in zip(plan,plan[1:]))
    assert all(w['unsafe_boundary'] for w in plan[:-1])
    assert all(w['begin_frame']==i*320000 for i,w in enumerate(plan))

def test_preceding_early_cut_never_allows_next_nominal_grid_to_exceed_budget():
    quiet=[(int(15.7*RATE),int(16.3*RATE)),(39*RATE,int(39.5*RATE))]
    plan=boundary.plan_frames(65*RATE,quiet)
    first=plan[0]['end_frame'];assert first<20*RATE
    assert plan[1]['nominal_grid_target_frame']==40*RATE
    assert plan[1]['end_frame']==first+20*RATE
    assert plan[1]['unsafe_boundary'] and plan[1]['end_frame']<39*RATE

@pytest.mark.parametrize('length,qualified',[(4784,False),(4800,True)])
def test_299ms_dip_is_not_pause_but_300ms_center_on_local_grid_can_qualify(length,qualified):
    begin=int(17.85*RATE)
    plan=boundary.plan_frames(30*RATE,[(begin,begin+length)])
    assert (plan[0]['quiet_range_frames'] is not None)==qualified
    if qualified:assert plan[0]['end_frame']==18*RATE

def test_no_grid_point_inside_exact_300ms_pause_never_weakens_margins():
    # Center=18.01s is not a 60ms point relative to begin=0.
    plan=boundary.plan_frames(30*RATE,[(int(17.86*RATE),int(18.16*RATE))])
    assert plan[0]['unsafe_boundary'] and plan[0]['end_frame']==20*RATE

def test_source_origin_anchors_nominal_grid_but_60ms_cut_anchors_local_begin():
    plan=boundary.plan_frames(30*RATE,[(int(17.48*RATE),int(18.56*RATE))],820*RATE)
    first=plan[0]
    assert first['end_frame']==int(18.36*RATE)
    assert first['end_frame']%960==0
    assert (first['source_origin_frames']+first['end_frame'])%960!=0
    assert first['quiet_range_frames'][0]+2400<=first['end_frame']<=first['quiet_range_frames'][1]-2400
    assert len(plan)==2

def test_offset_clip_uses_original_grid_not_twenty_seconds_from_clip_zero():
    plan=boundary.plan_frames(30*RATE,[(int(13.58*RATE),int(14.12*RATE))],645*RATE)
    assert len(plan)==2 and plan[0]['nominal_grid_target_frame']==15*RATE
    assert plan[0]['end_frame']==int(13.92*RATE)

def test_tail_never_pads_or_discards_pcm_frames():
    frames=30*RATE+137
    plan=boundary.plan_frames(frames,[(int(17.48*RATE),int(18.56*RATE))],820*RATE)
    assert plan[-1]['end_frame']==frames and sum(w['end_frame']-w['begin_frame'] for w in plan)==frames

def test_pcm_planning_does_not_edit_gain_resample_or_drop_real_repeats_and_digits(tmp_path):
    # Planner sees only PCM; arbitrary non-silent runs are preserved byte-for-byte.
    audio=tmp_path/'synthetic.wav';samples=bytearray(b'\x70\x17'*(30*RATE))
    samples[int(17.48*RATE)*2:int(18.56*RATE)*2]=b'\0'*(int(18.56*RATE)-int(17.48*RATE))*2
    with wave.open(str(audio),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(RATE);f.writeframes(samples)
    before=hashlib.sha256(audio.read_bytes()).hexdigest();plan=boundary.plan_wav(audio)
    with wave.open(str(audio),'rb') as f:pcm=f.readframes(f.getnframes())
    assembled=b''.join(pcm[w['begin_frame']*2:w['end_frame']*2] for w in plan)
    assert assembled==samples and hashlib.sha256(audio.read_bytes()).hexdigest()==before

def test_pcm_planning_honors_existing_attempt_cancel_callback(tmp_path):
    from tests.test_asr_checkpoint import write_wave
    audio=tmp_path/'synthetic.wav';write_wave(audio,3);before=audio.read_bytes();seen=[]
    def active():
        seen.append(1)
        if len(seen)==2:raise InterruptedError('synthetic cancellation')
    with pytest.raises(InterruptedError):boundary.plan_wav(audio,active)
    assert audio.read_bytes()==before

def runtime(tmp_path,monkeypatch):
    from tests.test_asr_checkpoint import fake_worker_runtime,write_wave
    from backend import asr_worker
    calls,controls=fake_worker_runtime(monkeypatch);controls['fail']=None
    monkeypatch.setattr(asr_worker,'check_alignment_source',lambda _:None)
    monkeypatch.setitem(sys.modules,'model',types.ModuleType('model'))
    model=tmp_path/'model';model.mkdir();(model/'config.yaml').write_text('synthetic');(model/'weights.bin').write_bytes(b'synthetic')
    for name in asr_worker.REVIEWED_ALIGNMENT:
        p=model/name;p.parent.mkdir(exist_ok=True);p.write_text('synthetic')
    config=tmp_path/'config.json';config.write_text(json.dumps({'nano_model':str(model),'nano_code':str(model)}))
    audio=tmp_path/'audio.wav';write_wave(audio,42)
    def run(attempt,policy='pause-safe-v1',provider='nano'):
        cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':attempt})
        output=tmp_path/'results'/attempt/'raw.json'
        monkeypatch.setattr(sys,'argv',['worker','--config',str(config),'--audio',str(audio),'--output',str(output),'--provider',provider,'--job-root',str(tmp_path),'--attempt-id',attempt,'--input-boundary-policy',policy])
        asr_worker.main();return cp.read_json(output)
    return calls,controls,run

def test_worker_resumes_variable_windows_and_isolates_default_grid_cache(tmp_path,monkeypatch):
    calls,controls,run=runtime(tmp_path,monkeypatch)
    controls['fail']=2
    with pytest.raises(RuntimeError,match='mid-job'):run('a')
    assert cp.durable_count(tmp_path)==1
    controls['fail']=None;value=run('b')
    assert value['resumed_chunks']==1 and value['input_plan'][0]['end_frame']==int(19.98*RATE)
    assert value['chunks'][1]['offset']==19.98 and value['engine']['input_boundary']['inferred_frames']==42*RATE
    count=len(calls);loads=controls['loads'];again=run('c')
    assert again['resumed_chunks']==3 and len(calls)==count and controls['loads']==loads
    fixed=run('d','fixed20')
    assert fixed['resumed_chunks']==0 and 'input_plan' not in fixed
    assert [c['offset'] for c in fixed['chunks']]==[0,20,40]

def test_worker_preserves_actual_repeated_words_and_numeric_tokens_without_text_rewrite(tmp_path,monkeypatch):
    calls,controls,run=runtime(tmp_path,monkeypatch)
    import funasr
    text='换一个换一个1.99欧New York'
    def generate(self,**kwargs):
        calls.append(kwargs)
        return [{'text':text,'timestamps':[{'token':text,'start_time':.1,'end_time':.2}]}]
    monkeypatch.setattr(funasr.AutoModel,'generate',generate)
    value=run('a')
    assert all(c['output'][0]['text']==text for c in value['chunks'])
    assert ''.join(c['output'][0]['text'] for c in value['chunks'])==text*3

def test_nano_2200_mib_gpu_gate_and_pause_provider_scope(tmp_path,monkeypatch):
    calls,controls,run=runtime(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match='不自动换模型'):run('a',provider='sensevoice')
    import torch
    torch.cuda.mem_get_info=lambda:(2199*1048576,8192*1048576)
    with pytest.raises(RuntimeError,match='可用显存不足'):run('b')
    assert not calls and controls['loads']==0

def test_variable_window_incremental_text_uses_the_bound_real_plan(tmp_path,monkeypatch):
    calls,controls,run=runtime(tmp_path,monkeypatch)
    from backend import incremental_transcript
    attempt='a'*32;run(attempt)
    manifest=cp.read_json(tmp_path/'asr-checkpoints'/cp.read_json(tmp_path/'asr_checkpoint_current.json')['signature']/'manifest.json')
    descriptor=manifest['descriptor']
    monkeypatch.setattr(incremental_transcript,'REVIEWED_ALIGNMENT',descriptor['alignment_code_sha256'])
    value=incremental_transcript.snapshot({'state':'running','asr_attempt_id':attempt,'input_preparation':{
        'audio_sha256':descriptor['audio_sha256'],'frames':descriptor['frames']}},tmp_path)
    assert value['stable_char_count']==3 and value['text']=='好'*3 and value['revision']
    assert value['transcript']['tokens'][1]['start']==descriptor['input_boundary']['plan'][1]['begin_frame']/RATE+.1
