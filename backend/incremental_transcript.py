"""Read-only snapshots of complete, source-bound durable ASR chunks."""
import copy,hashlib,re
from pathlib import Path
from .asr_checkpoint import read_json,encode,file_sha,VERSION
from .asr_worker import REVIEWED_ALIGNMENT
from .config import ASR_WORKER
from .transcript import normalize,clean_text
from . import asr_pause_boundary

def digest(value):return hashlib.sha256(encode(value)).hexdigest()
def character_count(text):return sum(not c.isspace() for c in text)

def input_windows(descriptor,frames,chunk_frames):
    """Prove the stored plan instead of treating variable cuts as a fixed grid."""
    if 'input_boundary' not in descriptor:
        total=(frames+chunk_frames-1)//chunk_frames
        if total>100000:return None
        return [(begin,min(chunk_frames,frames-begin)) for begin in range(0,frames,chunk_frames)]
    boundary=descriptor['input_boundary']
    if not isinstance(boundary,dict) or boundary.get('settings')!=asr_pause_boundary.SETTINGS:return None
    # Frozen imports may live in the Python archive; the worker uses the
    # separately shipped source beside ASR_WORKER, so bind to those bytes.
    try:code_sha=file_sha(ASR_WORKER.with_name('asr_pause_boundary.py'))
    except OSError:return None
    if boundary.get('code_sha256')!=code_sha:return None
    plan=boundary.get('plan')
    if not isinstance(plan,list) or not 0<len(plan)<=100000:return None
    windows=[];previous=0
    for index,window in enumerate(plan):
        if not isinstance(window,dict):return None
        begin,end=window.get('begin_frame'),window.get('end_frame')
        if any(type(window.get(key)) is not int for key in ('index','begin_frame','end_frame','source_origin_frames')):return None
        if window['index']!=index or window['source_origin_frames']!=0 or begin!=previous or not begin<end<=frames:return None
        if end-begin>asr_pause_boundary.SETTINGS['maximum_input_frames']:return None
        windows.append((begin,end-begin));previous=end
    return windows if previous==frames else None

def chunk_text(chunk):
    outputs=chunk.get('output')
    if not isinstance(outputs,list):raise ValueError('invalid_chunk_output')
    text=[]
    for output in outputs:
        if not isinstance(output,dict):raise ValueError('invalid_chunk_text')
        value=output.get('text')
        if value is not None and not isinstance(value,str):raise ValueError('invalid_chunk_text')
        text.append(clean_text(value))
    return ''.join(text)
def snapshot(job,folder):
    attempt=job.get('asr_attempt_id')
    base={'mode':'completed-chunk-incremental','native_streaming':False,'attempt_id':attempt,
          'complete':False,'stable_char_count':0,'stable':True,'text':'','segments':[],'revision':None,'transcript':None,
          'analysis_source_status':'pending','analysis_source_reason':None}
    if job.get('asr_exit_guard_pending') or job.get('asr_exit_unconfirmed'):
        base.update(stable=False,analysis_source_reason='asr_exit_unconfirmed');return base
    if job.get('state')=='completed' and not job.get('asr_exit_guard_pending') and not job.get('asr_exit_unconfirmed'):
        transcript=job.get('transcript')
        if isinstance(transcript,dict) and isinstance(transcript.get('segments'),list):
            base.update(complete=True,transcript=copy.deepcopy(transcript),segments=copy.deepcopy(transcript['segments']),text=transcript.get('text',''),
                        analysis_source_status='ready' if transcript['segments'] else 'unavailable',
                        analysis_source_reason=None if transcript['segments'] else 'reliable_sources_unavailable',
                        stable_char_count=character_count(transcript.get('text','')),revision=digest({'attempt':attempt,'transcript':transcript}))
        return base
    if not isinstance(attempt,str) or not re.fullmatch('[0-9a-f]{32}',attempt):return base
    folder=Path(folder);lease=read_json(folder/'asr_attempt.json');progress=read_json(folder/'asr_progress.json');current=read_json(folder/'asr_checkpoint_current.json')
    cancelled=read_json(folder/'asr_cancel.json')
    if isinstance(cancelled,dict) and cancelled.get('attempt_id')==attempt:
        base.update(cancelled=True,stable=False);return base
    if not isinstance(lease,dict) or lease.get('attempt_id')!=attempt or not isinstance(progress,dict) or progress.get('attempt_id')!=attempt:return base
    signature=(current or {}).get('signature') if isinstance(current,dict) else None
    if not isinstance(signature,str) or not re.fullmatch('[0-9a-f]{64}',signature) or progress.get('checkpoint_signature')!=signature:return base
    root=folder/'asr-checkpoints'/signature;manifest=read_json(root/'manifest.json')
    descriptor=(manifest or {}).get('descriptor') if isinstance(manifest,dict) else None
    if not isinstance(descriptor,dict) or manifest.get('version')!=VERSION or manifest.get('signature')!=signature or digest({'version':VERSION,**descriptor})!=signature:return base
    receipt=job.get('input_preparation') or {};bound=descriptor.get('input_preparation') or {}
    if descriptor.get('provider')!='nano' or descriptor.get('alignment_code_sha256')!=REVIEWED_ALIGNMENT:return base
    if descriptor.get('audio_sha256')!=receipt.get('audio_sha256') or descriptor.get('frames')!=receipt.get('frames') or bound.get('source_sha256')!=receipt.get('source_sha256'):return base
    rate,frames,chunk_frames=descriptor.get('sample_rate'),descriptor.get('frames'),descriptor.get('chunk_frames')
    if type(rate) is not int or rate!=16000 or type(descriptor.get('channels')) is not int or descriptor['channels']!=1 or type(frames) is not int or frames<=0 or type(chunk_frames) is not int or chunk_frames<=0:return base
    windows=input_windows(descriptor,frames,chunk_frames)
    if windows is None or type(progress.get('completed_chunks')) is not int:return base
    total=len(windows)
    limit=min(total,max(0,progress['completed_chunks']));chunks=[]
    for i in range(limit):
        begin,count=windows[i];record=read_json(root/f'chunk-{i:06d}.json')
        if not isinstance(record,dict):break
        chunk=record.get('chunk')
        if any(type(record.get(key)) is not int for key in ('index','begin_frame','frames','sample_rate')):break
        if not isinstance(chunk,dict) or (record.get('signature'),record.get('index'),record.get('begin_frame'),record.get('frames'),record.get('sample_rate'))!=(signature,i,begin,count,rate):break
        if record.get('sha256')!=digest(chunk) or chunk.get('offset')!=begin/rate or chunk.get('duration')!=count/rate:break
        try:chunk_text(chunk)
        except (ValueError,TypeError):break
        chunks.append(chunk)
    if not chunks:return base
    engine={'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}
    text=''.join(chunk_text(chunk) for chunk in chunks)
    try:transcript=normalize(chunks,frames/rate,engine)
    except (ValueError,KeyError,TypeError,OverflowError):transcript=None
    # A resumed attempt can replace the lease while the reader is validating files.
    if read_json(folder/'asr_attempt.json')!=lease or read_json(folder/'asr_checkpoint_current.json')!=current:return base
    cancellation=read_json(folder/'asr_cancel.json')
    if isinstance(cancellation,dict) and cancellation.get('attempt_id')==attempt:
        base.update(cancelled=True,stable=False);return base
    sources=transcript['segments'] if transcript else []
    base.update(transcript=transcript,segments=sources,text=text,completed_chunks=len(chunks),total_chunks=total,
                finishing=len(chunks)==total,
                analysis_source_status='ready' if sources else 'unavailable',
                analysis_source_reason=None if sources else 'reliable_sources_unavailable',
                stable_char_count=character_count(text),revision=digest({'attempt':attempt,'checkpoint_signature':signature,'chunks':chunks}))
    return base

def opening_snapshot(value,threshold=1000):
    """A canonical source prefix; sentence preferred, existing source boundary otherwise."""
    if value.get('stable') is not True or value.get('stable_char_count',0)<threshold or not value.get('transcript'):return None
    original=value['transcript'];text='';selected=[];fallback=None;segments=original.get('segments',[])
    for index,segment in enumerate(segments):
        selected.append(copy.deepcopy(segment));text+=segment['text']
        ending=segment['text'].rstrip('”’」』）》】)]}').rstrip()
        # Periods in decimals never terminate an opening scope.
        sentence=bool(ending) and ending[-1] in '。！？!?；;'
        # normalize's last cue can grow, even after a sentence-ending mark
        # when the next durable chunk begins with a closing quote.
        # Do not spend the one opening reservation on that mutable boundary.
        if index==len(segments)-1 and 'token_end' in segment:continue
        if character_count(text)>=threshold and (sentence or fallback is None):
            transcript=copy.deepcopy(original);transcript.update(text=text,segments=copy.deepcopy(selected))
            if selected and 'token_end' in selected[-1]:
                end=selected[-1]['token_end']
                for key in ('tokens','words','timestamps'):
                    if isinstance(transcript.get(key),list):transcript[key]=transcript[key][:end]
            candidate={'transcript':transcript,'revision':digest({'attempt':value.get('attempt_id'),'scope':'opening','transcript':transcript}),
                       'stable_char_count':character_count(text),'scope':'opening','provisional_scope':True}
            if sentence:return candidate
            if fallback is None:fallback=candidate
    return fallback
