"""Read-only snapshots of complete, source-bound durable ASR chunks."""
import copy,hashlib,math,re
from pathlib import Path
from .asr_checkpoint import read_json,encode,VERSION
from .asr_worker import REVIEWED_ALIGNMENT
from .transcript import normalize,SEGMENTATION_VERSION

def digest(value):return hashlib.sha256(encode(value)).hexdigest()
def character_count(text):return sum(not c.isspace() for c in text)
def snapshot(job,folder):
    attempt=job.get('asr_attempt_id')
    base={'mode':'completed-chunk-incremental','native_streaming':False,'attempt_id':attempt,
          'complete':False,'stable_char_count':0,'stable':True,'segments':[],'revision':None,'transcript':None}
    if job.get('state')=='completed' and not job.get('asr_exit_guard_pending') and not job.get('asr_exit_unconfirmed'):
        transcript=job.get('transcript')
        if isinstance(transcript,dict) and isinstance(transcript.get('segments'),list):
            base.update(complete=True,transcript=copy.deepcopy(transcript),segments=copy.deepcopy(transcript['segments']),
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
    # The existing reader proves fixed-grid chunks only. Candidate variable
    # windows wait for final publication instead of masquerading as that grid.
    if descriptor.get('input_boundary'):return base
    receipt=job.get('input_preparation') or {};bound=descriptor.get('input_preparation') or {}
    if descriptor.get('provider')!='nano' or descriptor.get('alignment_code_sha256')!=REVIEWED_ALIGNMENT:return base
    if descriptor.get('audio_sha256')!=receipt.get('audio_sha256') or descriptor.get('frames')!=receipt.get('frames') or bound.get('source_sha256')!=receipt.get('source_sha256'):return base
    rate,frames,chunk_frames=descriptor.get('sample_rate'),descriptor.get('frames'),descriptor.get('chunk_frames')
    if rate!=16000 or descriptor.get('channels')!=1 or type(frames) is not int or frames<=0 or type(chunk_frames) is not int or chunk_frames<=0:return base
    total=(frames+chunk_frames-1)//chunk_frames
    if total>100000 or type(progress.get('completed_chunks')) is not int:return base
    limit=min(total,max(0,progress['completed_chunks']));chunks=[]
    for i in range(limit):
        begin=i*chunk_frames;count=min(chunk_frames,frames-begin);record=read_json(root/f'chunk-{i:06d}.json')
        if not isinstance(record,dict):break
        chunk=record.get('chunk')
        if not isinstance(chunk,dict) or (record.get('signature'),record.get('index'),record.get('begin_frame'),record.get('frames'),record.get('sample_rate'))!=(signature,i,begin,count,rate):break
        if record.get('sha256')!=digest(chunk) or chunk.get('offset')!=begin/rate or chunk.get('duration')!=count/rate:break
        chunks.append(chunk)
    if not chunks:return base
    engine={'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}
    try:transcript=normalize(chunks,frames/rate,engine)
    except (ValueError,KeyError,TypeError,OverflowError):return base
    # A resumed attempt can replace the lease while the reader is validating files.
    if read_json(folder/'asr_attempt.json')!=lease or read_json(folder/'asr_checkpoint_current.json')!=current:return base
    base.update(transcript=transcript,segments=transcript['segments'],completed_chunks=len(chunks),total_chunks=total,
                finishing=len(chunks)==total,
                stable_char_count=character_count(transcript['text']),revision=digest({'attempt':attempt,'chunks':chunks,'segmentation':SEGMENTATION_VERSION}))
    return base

def opening_snapshot(value,threshold=1000):
    """First complete sentence boundary at/after the stable Unicode threshold."""
    if value.get('stable_char_count',0)<threshold or not value.get('transcript'):return None
    original=value['transcript'];text='';selected=[]
    for segment in original.get('segments',[]):
        selected.append(copy.deepcopy(segment));text+=segment['text']
        ending=segment['text'].rstrip('”’」』）》】)]}').rstrip()
        # Periods in decimals never terminate an opening scope.
        sentence=bool(ending) and ending[-1] in '。！？!?；;'
        if character_count(text)>=threshold and sentence:
            transcript=copy.deepcopy(original);transcript.update(text=text,segments=selected)
            if selected and 'token_end' in selected[-1]:
                end=selected[-1]['token_end']
                for key in ('tokens','words','timestamps'):
                    if isinstance(transcript.get(key),list):transcript[key]=transcript[key][:end]
            return {'transcript':transcript,'revision':digest({'attempt':value.get('attempt_id'),'scope':'opening','transcript':transcript}),
                    'stable_char_count':character_count(text),'scope':'opening','provisional_scope':True}
    return None
