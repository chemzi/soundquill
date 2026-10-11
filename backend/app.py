import asyncio
import json
import os
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .config import ROOT, DATA, runtime_config, binary
from .transcript import normalize, render_srt, render_vtt

ALLOWED = {'.mp4','.mkv','.mov','.mp3','.wav'}
ORIGINS = {'http://127.0.0.1:1420','http://localhost:1420','http://127.0.0.1:8765','tauri://localhost','http://tauri.localhost'}
@asynccontextmanager
async def lifespan(app):
    # A stopped service cannot silently resume an earlier subprocess.
    with db() as con:
        rows = con.execute('SELECT id,metadata FROM jobs').fetchall()
        for identifier, metadata in rows:
            job = json.loads(metadata)
            if job['state'] in ('queued', 'running', 'cancelling'):
                job.update(state='failed', stage='failed', exports=[], error='上次任务因服务中断而停止，请重新导入。')
                con.execute('UPDATE jobs SET metadata=? WHERE id=?', (json.dumps(job,ensure_ascii=False),identifier))
    yield
    for job in list(jobs.values()):
        if job['state'] not in ('completed','failed','cancelled'):
            job['cancel_event'].set()
            process = job.get('process')
            if process and process.poll() is None:
                process.terminate()

app = FastAPI(title='SoundQuill', version='0.1.0', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=list(ORIGINS), allow_methods=['GET','POST'], allow_headers=['Content-Type'])
DATA.mkdir(exist_ok=True)
jobs = {}
gpu_lock = threading.Lock()

def db():
    con = sqlite3.connect(DATA/'soundquill.sqlite3')
    con.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, metadata TEXT NOT NULL)')
    return con

def save(job):
    public = {k:v for k,v in job.items() if k not in ('cancel_event','process','folder','lock')}
    with db() as con:
        con.execute('INSERT OR REPLACE INTO jobs VALUES (?,?)', (job['id'],json.dumps(public,ensure_ascii=False)))
    return public

@app.middleware('http')
async def local_only(request: Request, next_call):
    origin = request.headers.get('origin')
    if origin and origin not in ORIGINS:
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'仅允许本地SoundQuill界面调用。'}, status_code=403)
    return await next_call(request)

def run_process(job, command, stage, timeout=300):
    if job['cancel_event'].is_set():
        raise InterruptedError('已取消')
    job['stage'] = stage
    save(job)
    log_path = job['folder']/f'{stage}.log'
    with log_path.open('wb') as log:
        child_env = os.environ.copy()
        if stage == 'transcribing':
            child_env.pop('PYTHONPATH', None)  # Keep the previously verified ASR environment intact.
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=child_env,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        job['process'] = process
        start = time.monotonic()
        try:
            while process.poll() is None:
                if job['cancel_event'].is_set():
                    process.terminate()
                    process.wait(timeout=15)
                    raise InterruptedError('已取消')
                if time.monotonic()-start > timeout:
                    process.kill()
                    process.wait()
                    raise TimeoutError(f'{stage}超时，任务已停止。')
                time.sleep(0.1)
            if process.returncode != 0:
                message = log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
                raise RuntimeError(f'{stage}失败：{message}')
        finally:
            job['process'] = None

def process_job(job):
    started = time.perf_counter()
    try:
        config = runtime_config()
        job['state'] = 'running'
        save(job)
        source = job['folder']/('input'+job['extension'])
        probe = subprocess.run([binary('ffprobe'),'-v','error','-show_streams','-show_format','-of','json',str(source)],
                               capture_output=True, text=True, timeout=30,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        if probe.returncode:
            raise ValueError('文件损坏或格式无法解析。')
        media = json.loads(probe.stdout)
        if not any(s.get('codec_type')=='audio' for s in media.get('streams',[])):
            raise ValueError('该文件没有音轨，未调用ASR或生成导出。')
        audio = job['folder']/'audio.wav'
        run_process(job,[binary('ffmpeg'),'-v','error','-nostdin','-y','-i',str(source),'-map','0:a:0','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio)],'extracting',300)
        import wave
        with wave.open(str(audio),'rb') as wav:
            duration = wav.getnframes()/wav.getframerate()
        if duration <= 0:
            raise ValueError('音轨为空，已停止。')
        job['duration'] = duration
        job['stage'] = 'waiting_gpu'
        save(job)
        while not gpu_lock.acquire(timeout=0.1):
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
        try:
            run_process(job,[config['asr_python'],'-B',str(ROOT/'backend/asr_worker.py'),'--config',str(ROOT/'.local-runtime.json'),
                             '--audio',str(audio),'--output',str(job['folder']/'raw.json'),'--provider',job['provider']],'transcribing',300)
        finally:
            gpu_lock.release()
        raw = json.loads((job['folder']/'raw.json').read_text(encoding='utf-8'))
        transcript = normalize(raw['chunks'],duration,raw['engine'])
        # Cancellation and export publication are serialized to avoid partial-success UI.
        with job['lock']:
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
            files = {'txt':transcript['text']+'\n','json':json.dumps(transcript,ensure_ascii=False,indent=2)}
            if transcript['segments']:
                files['srt'] = render_srt(transcript)
                files['vtt'] = render_vtt(transcript)
            for ext, content in files.items():
                target = job['folder']/f'transcript.{ext}'
                temp = target.with_suffix('.tmp')
                temp.write_text(content,encoding='utf-8')
                temp.replace(target)
            job.update(state='completed',stage='completed',exports=list(files),transcript=transcript,
                       warnings=transcript['warnings'],elapsed_s=time.perf_counter()-started)
            save(job)
    except InterruptedError:
        job.update(state='cancelled',stage='cancelled',exports=[])
        save(job)
    except Exception as error:
        job.update(state='failed',stage='failed',error=str(error),exports=[])
        save(job)

@app.get('/api/health')
def health():
    try:
        config = runtime_config()
        return {'ready':True,'version':'0.1.0','providers':['nano','sensevoice'] if config.get('sensevoice_model') else ['nano']}
    except Exception as error:
        return {'ready':False,'version':'0.1.0','error':str(error)}

@app.get('/api/jobs')
def history():
    with db() as con:
        entries = [json.loads(row[0]) for row in con.execute('SELECT metadata FROM jobs ORDER BY rowid DESC LIMIT 50')]
    return entries

@app.post('/api/jobs')
async def create_job(file: UploadFile=File(...), provider: str='nano'):
    extension = Path(file.filename or '').suffix.lower()
    if extension not in ALLOWED:
        raise HTTPException(400,'支持 MP4、MKV、MOV、MP3、WAV，请选择有效音视频文件。')
    if provider not in ('nano','sensevoice'):
        raise HTTPException(400,'未知ASR引擎。')
    identifier = uuid.uuid4().hex
    folder = DATA/identifier
    folder.mkdir()
    source = folder/('input'+extension)
    size = 0
    with source.open('wb') as sink:
        while chunk := await file.read(1024*1024):
            size += len(chunk)
            if size > 2*1024**3:
                sink.close()
                source.unlink(missing_ok=True)
                folder.rmdir()
                raise HTTPException(413,'当前版本单文件上限2GiB。')
            sink.write(chunk)
    if not size:
        source.unlink()
        folder.rmdir()
        raise HTTPException(400,'空文件，未创建转写任务。')
    job = dict(id=identifier,name=Path(file.filename).name,extension=extension,provider=provider,state='queued',stage='queued',
               exports=[],error=None,warnings=[],folder=folder,cancel_event=threading.Event(),lock=threading.Lock(),process=None)
    jobs[identifier] = job
    save(job)
    threading.Thread(target=process_job,args=(job,),daemon=True).start()
    return save(job)

def lookup(identifier):
    if identifier in jobs:
        job = jobs[identifier]
        public = save(job)
        progress = job['folder']/'asr_progress.json'
        if progress.exists():
            try: public['progress'] = json.loads(progress.read_text(encoding='utf-8'))
            except (OSError,ValueError): pass
        return public
    with db() as con:
        row = con.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()
    if not row:
        raise HTTPException(404,'任务不存在。')
    return json.loads(row[0])

@app.get('/api/jobs/{identifier}')
def get_job(identifier: str):
    return lookup(identifier)

@app.post('/api/jobs/{identifier}/cancel')
def cancel(identifier: str):
    job = jobs.get(identifier)
    if not job:
        raise HTTPException(409,'此任务不在当前会话运行。')
    with job['lock']:
        if job['state'] in ('completed','failed','cancelled'):
            return lookup(identifier)
        job['cancel_event'].set()
        job.update(state='cancelling',stage='cancelling',exports=[])
        save(job)
    return lookup(identifier)

@app.get('/api/jobs/{identifier}/export/{extension}')
def export(identifier: str, extension: str):
    job = lookup(identifier)
    if job['state'] != 'completed' or extension not in job['exports']:
        raise HTTPException(409,'任务未成功完成，或此格式没有可靠数据。')
    if extension not in ('txt','json','srt','vtt'):
        raise HTTPException(400,'未知导出格式。')
    return FileResponse(DATA/identifier/f'transcript.{extension}',filename=f'SoundQuill-{identifier[:8]}.{extension}')

@app.get('/api/jobs/{identifier}/media')
def job_media(identifier: str):
    job = lookup(identifier)
    return FileResponse(DATA/identifier/('input'+job['extension']))

if (ROOT/'dist').is_dir():
    app.mount('/',StaticFiles(directory=ROOT/'dist',html=True),name='frontend')
