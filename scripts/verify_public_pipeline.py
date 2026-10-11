"""At most 10 minutes of local public-media tests; writes ignored evidence."""
import json
import time
import subprocess
from pathlib import Path
import httpx
import srt

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'evidence'/'v0.1.1'/'public_short'
EVIDENCE.mkdir(parents=True,exist_ok=True)
config=json.loads((ROOT/'.local-runtime.json').read_text(encoding='utf-8-sig'))
sample=Path(config['nano_model'])/'example'/'zh.mp3'
deadline=time.monotonic()+600
client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=30)
bootstrap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'})
bootstrap.raise_for_status()
client.headers['X-SoundQuill-Session']=bootstrap.json()['capability']
results=[]

def upload(path):
    with path.open('rb') as source:
        response=client.post('/api/jobs',files={'file':(path.name,source)})
    response.raise_for_status()
    return response.json()['id']

def await_terminal(identifier):
    while time.monotonic()<deadline:
        job=client.get(f'/api/jobs/{identifier}').json()
        if job['state'] in ('completed','failed','cancelled'):
            return job
        time.sleep(.25)
    client.post(f'/api/jobs/{identifier}/cancel')
    raise TimeoutError('Public test budget 600 seconds reached; cancelled outstanding job')

def main():
    started=time.perf_counter()
    video=EVIDENCE/'public_zh_video.mp4'
    silent=EVIDENCE/'no_audio.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=0x34302b:s=640x360:r=12','-i',str(sample),'-shortest','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(video)],check=True)
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=s=160x90:r=5','-t','1','-an',str(silent)],check=True)
    identifier=upload(video)
    job=await_terminal(identifier)
    assert job['state']=='completed',job.get('error')
    exports={}
    for ext in ('txt','srt','json'):
        response=client.get(f'/api/jobs/{identifier}/export/{ext}')
        response.raise_for_status()
        (EVIDENCE/f'actual.{ext}').write_bytes(response.content)
        exports[ext]=len(response.content)
    transcript=json.loads((EVIDENCE/'actual.json').read_text(encoding='utf-8'))
    cues=list(srt.parse((EVIDENCE/'actual.srt').read_text(encoding='utf-8')))
    assert cues and transcript['tokens'] and transcript['timestamp_source']=='nano-local-ctc-forced-alignment'
    assert all(0<=c.start.total_seconds()<c.end.total_seconds()<=transcript['duration']+.1 for c in cues)
    results.append({'test':'public_video_real_asr_exports','status':'passed','job':job,'export_bytes':exports,'cue_count':len(cues)})
    identifier=upload(silent)
    job=await_terminal(identifier)
    assert job['state']=='failed' and '没有音轨' in job['error'] and not job['exports']
    assert client.get(f'/api/jobs/{identifier}/export/srt').status_code==409
    results.append({'test':'no_audio','status':'passed','job':job})
    identifier=upload(sample)
    while time.monotonic()<deadline:
        job=client.get(f'/api/jobs/{identifier}').json()
        if job['stage']=='transcribing':break
        if job['state'] in ('failed','completed'):raise AssertionError('Expected cancellable running worker')
        time.sleep(.1)
    client.post(f'/api/jobs/{identifier}/cancel').raise_for_status()
    job=await_terminal(identifier)
    assert job['state']=='cancelled' and not job['exports']
    assert client.get(f'/api/jobs/{identifier}/export/json').status_code==409
    results.append({'test':'cancel_real_asr_worker','status':'passed','job':job})
    report={'wall_s':time.perf_counter()-started,'budget_s':600,'sample_source':'https://huggingface.co/FunAudioLLM/SenseVoiceSmall/blob/main/example/zh.mp3',
            'video_note':'Generated color video plus official public audio; AAC re-encoding differs from Phase0 WAV.', 'tests':results}
    (EVIDENCE/'pipeline_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'wall_s':report['wall_s'],'tests':[{k:r[k] for k in ('test','status')} for r in results]},ensure_ascii=False))

if __name__=='__main__':
    main()
