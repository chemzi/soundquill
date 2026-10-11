"""One >1 minute synthetic stress test, bounded by a shared 900s test budget.
Repeated official short audio is not an accuracy benchmark or licensed long corpus.
No network acquisition, model install, or private media access.
"""
import hashlib
import json
import subprocess
import threading
import time
import wave
from pathlib import Path
import httpx
import srt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence' / 'v0.1.1' / 'after_audit'
OUT.mkdir(parents=True, exist_ok=True)
client = httpx.Client(base_url='http://127.0.0.1:8765', timeout=30)
bootstrap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'})
bootstrap.raise_for_status()
client.headers['X-SoundQuill-Session']=bootstrap.json()['capability']
start = time.monotonic()
deadline = start + 900
gpu_samples, gpu_errors, results = [], [], []
stop = threading.Event()
report = {'budget_s':900, 'synthetic':True, 'accuracy_evaluation':False,
          'repetitions':13, 'source':'https://huggingface.co/FunAudioLLM/SenseVoiceSmall/blob/main/example/zh.mp3',
          'asset_license_note':'Existing official demo audio. No separate audio-asset license verified; no redistribution.',
          'desktop_qa':'BLOCKED: native computer APIs disabled; node_repl unavailable; web UI is not desktop acceptance'}

def gpu_monitor():
    while not stop.is_set():
        try:
            output = subprocess.run(['nvidia-smi','--query-gpu=memory.used,memory.free',
                                     '--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,
                                    creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
            used, free = [int(v.strip()) for v in output.split(',')]
            gpu_samples.append({'elapsed_s':time.monotonic()-start,'used_mib':used,'free_mib':free})
        except Exception as error:
            gpu_errors.append(str(error))
        stop.wait(.25)

def upload(path):
    with path.open('rb') as source:
        response=client.post('/api/jobs',files={'file':(path.name,source)})
    response.raise_for_status()
    return response.json()['id']

def await_terminal(identifier):
    previous = None
    while time.monotonic() < deadline:
        response = client.get(f'/api/jobs/{identifier}')
        response.raise_for_status()
        job = response.json()
        phase = (job['stage'],job.get('progress',{}).get('completed_chunks'))
        if phase != previous:
            print(json.dumps({'id':identifier,'stage':phase[0],'done':phase[1]},ensure_ascii=False),flush=True)
            previous=phase
        if job['state'] in ('completed','failed','cancelled'):
            return job
        time.sleep(.25)
    client.post(f'/api/jobs/{identifier}/cancel').raise_for_status()
    raise TimeoutError('900s cumulative budget reached; cancellation requested')

def interval_union(intervals):
    total, end = 0.0, 0.0
    for begin, finish in sorted(intervals):
        total += max(0.0, finish-max(begin,end))
        end=max(end,finish)
    return total

def main():
    thread=threading.Thread(target=gpu_monitor,daemon=True)
    thread.start()
    active = None
    try:
        sample = ROOT.parent/'HearAI_Phase0_v0.1.0_20261011'/'public_zh_16k.wav'
        report['source_wav_sha256']=hashlib.sha256(sample.read_bytes()).hexdigest()
        stress=OUT/'synthetic_repeated_zh_73s.wav'
        with wave.open(str(sample),'rb') as source:
            params=source.getparams()
            frames=source.readframes(source.getnframes())
        with wave.open(str(stress),'wb') as target:
            target.setparams(params)
            target.writeframes(frames*13)
        report['input_duration_s']=params.nframes/params.framerate*13
        report['input_bytes']=stress.stat().st_size
        report['input_sha256']=hashlib.sha256(stress.read_bytes()).hexdigest()
        active=upload(stress)
        job=await_terminal(active)
        report['stress_job']=job
        active=None
        if job['state']=='completed':
            for ext in ('txt','srt','json'):
                response=client.get(f'/api/jobs/{job["id"]}/export/{ext}')
                response.raise_for_status()
                (OUT/f'stress_actual.{ext}').write_bytes(response.content)
            transcript=json.loads((OUT/'stress_actual.json').read_text(encoding='utf-8'))
            cues=list(srt.parse((OUT/'stress_actual.srt').read_text(encoding='utf-8')))
            text=(OUT/'stress_actual.txt').read_text(encoding='utf-8').strip()
            assert text==transcript['text'] and ''.join(c.content for c in cues)==text
            assert cues and transcript['tokens']==transcript['timestamps']
            starts=[c.start.total_seconds() for c in cues]
            assert starts==sorted(starts)
            assert all(0<=c.start.total_seconds()<c.end.total_seconds()<=job['duration']+.1 for c in cues)
            timed=interval_union([(c.start.total_seconds(),c.end.total_seconds()) for c in cues])
            report['coverage']={'cue_count':len(cues),'token_count':len(transcript['tokens']),
                'first_cue_s':starts[0],'last_cue_end_s':cues[-1].end.total_seconds(),
                'cue_union_duration_s':timed,'cue_union_ratio':timed/job['duration'],
                'cues_cover_final_chunk':starts[-1]>=60,
                'note':'Timed cue union includes intra-cue silence; it is not recognized-speech recall or CER/WER.'}
            assert report['coverage']['cues_cover_final_chunk']
            results.append({'test':'synthetic_73s_three_export_roundtrip','status':'passed'})
        else:
            assert not job['exports']
            results.append({'test':'synthetic_73s_three_export_roundtrip','status':'failed','error':job.get('error')})
        empty=client.post('/api/jobs',files={'file':('empty.wav',b'')})
        assert empty.status_code==400
        results.append({'test':'empty_upload','status':'passed','http':400})
        corrupt=OUT/'corrupt.wav'
        corrupt.write_bytes(b'public test fixture: not audio')
        active=upload(corrupt)
        invalid=await_terminal(active)
        active=None
        assert invalid['state']=='failed' and not invalid['exports'] and invalid['error']=='文件损坏或格式无法解析。'
        assert client.get(f'/api/jobs/{invalid["id"]}/export/txt').status_code==409
        results.append({'test':'corrupt_media','status':'passed','job':invalid})
        silent=ROOT/'evidence'/'v0.1.0'/'no_audio.mp4'
        active=upload(silent)
        invalid=await_terminal(active)
        active=None
        assert invalid['state']=='failed' and not invalid['exports']
        results.append({'test':'no_audio','status':'passed','job':invalid})
        active=upload(sample)
        while time.monotonic()<deadline:
            running=client.get(f'/api/jobs/{active}').json()
            if running['stage']=='transcribing':break
            if running['state'] in ('failed','completed'):raise AssertionError(running)
            time.sleep(.1)
        client.post(f'/api/jobs/{active}/cancel').raise_for_status()
        cancelled=await_terminal(active)
        active=None
        assert cancelled['state']=='cancelled' and not cancelled['exports']
        results.append({'test':'cancel_actual_worker','status':'passed','job':cancelled})
    except Exception as error:
        report['harness_error']=str(error)
        if active:
            client.post(f'/api/jobs/{active}/cancel')
        raise
    finally:
        stop.set()
        thread.join(timeout=6)
        report.update(wall_s=time.monotonic()-start,tests=results,gpu_samples=gpu_samples,gpu_sampling_errors=gpu_errors)
        report['whole_gpu_peak_used_mib']=max((r['used_mib'] for r in gpu_samples),default=None)
        report['gpu_note']='Entire GPU sampled at nominal .25s plus nvidia-smi command cost; includes other apps and may miss brief peaks.'
        (OUT/'extended_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'wall_s':report['wall_s'],'tests':[{k:r[k] for k in ('test','status')} for r in results],
                          'harness_error':report.get('harness_error')},ensure_ascii=False),flush=True)

if __name__=='__main__':
    main()
