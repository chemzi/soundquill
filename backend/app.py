import asyncio
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
import uuid
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .config import ROOT, DATA, ASR_WORKER, runtime_config, runtime_config_path, binary
from .external_process import spawn
from .process_diagnostics import record as record_process
from .transcript import normalize, render_srt, render_vtt

ALLOWED = {'.mp4','.mkv','.mov','.mp3','.wav'}
ORIGINS = {'http://127.0.0.1:1420','http://localhost:1420','http://127.0.0.1:8765','tauri://localhost','http://tauri.localhost'}
@asynccontextmanager
async def lifespan(app):
    app.state.session_capability = secrets.token_urlsafe(32)
    analysis_service.recover()
    # A stopped service cannot silently resume an earlier subprocess.
    with db() as con:
        rows = con.execute('SELECT id,metadata FROM jobs').fetchall()
        for identifier, metadata in rows:
            job = json.loads(metadata)
            if job['state'] in ('queued', 'running', 'cancelling'):
                job.update(state='failed', stage='failed', exports=[], error='上次任务因服务中断而停止，请重新导入。')
                con.execute('UPDATE jobs SET metadata=? WHERE id=?', (json.dumps(job,ensure_ascii=False),identifier))
            if job.get('summary_status') in ('queued','running','cancelling'):
                job.update(summary_status='failed',summary=None,summary_error='上次摘要因服务中断而停止，请重新生成。')
                con.execute('UPDATE jobs SET metadata=? WHERE id=?',(json.dumps(job,ensure_ascii=False),identifier))
    yield
    await asyncio.to_thread(analysis_service.shutdown)
    for job in list(jobs.values())+list(summary_runs.values()):
        job['cancel_event'].set()
        process = job.get('process')
        if process:
            terminate_owned(process)
    for job in list(jobs.values())+list(summary_runs.values()):
        thread = job.get('thread')
        if thread:
            await asyncio.to_thread(thread.join, 15)
    app.state.session_capability = None

app = FastAPI(title='SoundQuill', version='0.1.4', lifespan=lifespan)
DATA.mkdir(parents=True,exist_ok=True)
jobs = {}
summary_runs = {}
summary_registry_lock = threading.Lock()
LOCAL_SUMMARY_ENABLED=False
gpu_lock = threading.Lock()

def db():
    con = sqlite3.connect(DATA/'soundquill.sqlite3')
    con.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, metadata TEXT NOT NULL)')
    return con

def save(job):
    public = {k:v for k,v in job.items() if k not in ('cancel_event','process','folder','lock','thread')}
    with db() as con:
        con.execute('INSERT OR REPLACE INTO jobs VALUES (?,?)', (job['id'],json.dumps(public,ensure_ascii=False)))
    return public

@app.middleware('http')
async def local_only(request: Request, next_call):
    from fastapi.responses import JSONResponse
    if len(request.headers.getlist('host')) != 1:
        return JSONResponse({'detail':'无效Host。'},status_code=400)
    if len(request.headers.getlist('origin')) > 1:
        return JSONResponse({'detail':'无效Origin。'},status_code=400)
    origin = request.headers.get('origin')
    if origin and origin not in ORIGINS:
        return JSONResponse({'detail':'仅允许本地SoundQuill界面调用。'}, status_code=403)
    path = request.url.path
    if request.method != 'OPTIONS' and path.startswith('/api/') and path not in ('/api/health','/api/session'):
        header = request.headers.getlist('x-soundquill-session')
        query = request.query_params.getlist('cap')
        file_route = request.method == 'GET' and re.fullmatch(r'/api/jobs/[0-9a-f]{32}/(?:media|export/(?:txt|srt|json|vtt))',path)
        valid_form = len(header)<=1 and len(query)<=1 and not (header and query) and (not query or file_route)
        provided = header[0] if header else (query[0] if query else '')
        expected = getattr(app.state,'session_capability',None)
        if not valid_form or not expected or not secrets.compare_digest(provided.encode('utf-8'),expected.encode('ascii')):
            return JSONResponse({'detail':'本地会话已失效，请重新连接。'},status_code=401)
    response = await next_call(request)
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
    if path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response

# Host validation wraps every request; CORS wraps authentication failures so a
# legitimate cross-origin WebView can observe 401 and renew its expired session.
app.add_middleware(CORSMiddleware, allow_origins=list(ORIGINS), allow_methods=['GET','POST','PATCH','DELETE'],
                   allow_headers=['Content-Type','X-SoundQuill-Session','X-SoundQuill-Bootstrap'])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost'], www_redirect=False)

@app.post('/api/session')
def bootstrap(request: Request):
    if request.headers.get('origin') not in ORIGINS or request.headers.getlist('x-soundquill-bootstrap') != ['1']:
        raise HTTPException(403,'仅允许本地界面建立临时会话。')
    return {'capability':app.state.session_capability}

def terminate_owned(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)

def run_process(job, command, stage, timeout=300, persist=None):
    log_path = job['folder']/f'{stage}.log'
    with log_path.open('wb') as log:
        child_env = os.environ.copy()
        if stage == 'transcribing':
            child_env.pop('PYTHONPATH', None)  # Keep the previously verified ASR environment intact.
        with job['lock']:
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
            job['stage'] = 'starting_worker' if stage == 'transcribing' else stage
            (persist or save)(job)
            record_process(job['folder'], stage, 'creating')
            try:
                process = spawn(command, external=stage in ('probing','extracting','transcribing'), stdout=log, stderr=subprocess.STDOUT, env=child_env,
                                           stdin=subprocess.DEVNULL if stage == 'transcribing' else None,
                                           creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            except Exception:
                record_process(job['folder'], stage, 'launch_failed', reason='spawn_error')
                raise
            job['process'] = process
            record_process(job['folder'], stage, 'created', pid=process.pid)
            job['stage'] = stage
            try:
                (persist or save)(job)
            except Exception:
                terminate_owned(process)
                record_process(job['folder'], stage, 'exited', pid=process.pid,
                               exit_code=process.returncode, reason='state_error')
                job['process'] = None
                raise
        start = time.monotonic()
        exit_reason = 'normal_exit'
        try:
            while process.poll() is None:
                if job['cancel_event'].is_set():
                    exit_reason = 'cancelled'
                    terminate_owned(process)
                    raise InterruptedError('已取消')
                if time.monotonic()-start > timeout:
                    exit_reason = 'timeout'
                    process.kill()
                    process.wait()
                    raise TimeoutError(f'{stage}超时，任务已停止。')
                time.sleep(0.1)
            if job['cancel_event'].is_set():
                exit_reason = 'cancelled'
                raise InterruptedError('已取消')
            if process.returncode != 0:
                exit_reason = 'nonzero_exit'
                message = log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
                raise RuntimeError(f'{stage}失败：{message}')
        finally:
            record_process(job['folder'], stage, 'exited', pid=process.pid,
                           exit_code=process.returncode, reason=exit_reason)
            with job['lock']:
                job['process'] = None
    return log_path

def process_job(job):
    started = time.perf_counter()
    try:
        with job['lock']:
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
            job['state'] = 'running'
            save(job)
        config = runtime_config()
        source = job['folder']/('input'+job['extension'])
        try:
            probe = run_process(job,[binary('ffprobe'),'-v','error','-show_streams','-show_format','-of','json',str(source)],'probing',30)
        except RuntimeError:
            raise ValueError('文件损坏或格式无法解析。')
        media = json.loads(probe.read_text(encoding='utf-8'))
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
            run_process(job,[config['asr_python'],'-B',str(ASR_WORKER),'--config',str(runtime_config_path()),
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
        return {'ready':True,'version':'0.1.4','providers':['nano','sensevoice'] if config.get('sensevoice_model') else ['nano'],
                'desktop_instance':os.environ.get('SOUNDQUILL_DESKTOP_INSTANCE')}
    except Exception as error:
        return {'ready':False,'version':'0.1.4','error':str(error),'desktop_instance':os.environ.get('SOUNDQUILL_DESKTOP_INSTANCE')}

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
    folder = new_storage_root()/identifier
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
               exports=[],error=None,warnings=[],folder=folder,storage_root=str(folder.parent),cancel_event=threading.Event(),lock=threading.Lock(),process=None)
    jobs[identifier] = job
    save(job)
    job['thread'] = threading.Thread(target=process_job,args=(job,),daemon=True)
    job['thread'].start()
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
    return FileResponse(project_folder(job)/f'transcript.{extension}',filename=f'SoundQuill-{identifier[:8]}.{extension}')

@app.get('/api/jobs/{identifier}/media')
def job_media(identifier: str):
    job = lookup(identifier)
    return FileResponse(project_folder(job)/('input'+job['extension']))

def save_summary(run):
    fields={'summary_status':run['state'],'summary_error':run.get('error'),'summary_progress':run.get('progress'),
            'summary_elapsed_s':run.get('elapsed_s')}
    fields['summary']=run.get('result')
    if run['id'] in jobs:jobs[run['id']].update(fields)
    with db() as con:
        row=con.execute('SELECT metadata FROM jobs WHERE id=?',(run['id'],)).fetchone()
        if row:
            metadata=json.loads(row[0]);metadata.update(fields)
            con.execute('UPDATE jobs SET metadata=? WHERE id=?',(json.dumps(metadata,ensure_ascii=False),run['id']))

def process_summary(run):
    from .summary import render_summary
    began=time.perf_counter()
    try:
        while not gpu_lock.acquire(timeout=.1):
            if run['cancel_event'].is_set():raise InterruptedError()
        try:
            if run['cancel_event'].is_set():raise InterruptedError()
            config=runtime_config()
            if getattr(sys,'frozen',False):command=[sys.executable,'summary-worker']
            else:command=[config.get('api_python',sys.executable),'-B','-m','backend.summary_worker']
            run['state']='running';save_summary(run)
            output=run['folder']/'summary.raw.json'
            output.unlink(missing_ok=True)
            run_process(run,command+['--config',str(runtime_config_path()),'--transcript',str(run['folder']/'transcript.json'),
                                    '--output',str(output)],'summarizing',300,persist=save_summary)
            result=json.loads(output.read_text(encoding='utf-8'))
            with run['lock']:
                if run['cancel_event'].is_set():raise InterruptedError()
                for name,value in [('summary.json',json.dumps(result,ensure_ascii=False,indent=2)),('summary.md',render_summary(result))]:
                    target=run['folder']/name
                    temp=target.with_suffix('.tmp');temp.write_text(value,encoding='utf-8');temp.replace(target)
                run.update(state='completed',result=result,elapsed_s=time.perf_counter()-began);save_summary(run)
        finally:gpu_lock.release()
    except InterruptedError:
        run.update(state='cancelled',error='摘要已取消。');save_summary(run)
    except Exception as error:
        run.update(state='failed',error=str(error));save_summary(run)

@app.post('/api/jobs/{identifier}/summary')
def start_summary(identifier:str):
    if not LOCAL_SUMMARY_ENABLED:raise HTTPException(409,'本地LLM摘要已暂停，请在项目分析中选择摘要角色、配置云API并确认文字发送范围。')
    job=lookup(identifier)
    if job['state']!='completed' or not job.get('transcript',{}).get('segments'):
        raise HTTPException(409,'摘要需要成功且带可靠时间段的转写。')
    # Complete ownership registration before exposing or starting a worker.
    # The same registry lock also binds cancellation to this registered run.
    with summary_registry_lock:
        old=summary_runs.get(identifier)
        if old and old['thread'].is_alive():raise HTTPException(409,'摘要任务已在运行。')
        run=dict(id=identifier,folder=project_folder(job),state='queued',stage='waiting_gpu',error=None,
                 cancel_event=threading.Event(),lock=threading.Lock(),process=None)
        run['thread']=threading.Thread(target=process_summary,args=(run,),daemon=True)
        summary_runs[identifier]=run;save_summary(run)
        run['thread'].start()
    return lookup(identifier)

@app.post('/api/jobs/{identifier}/summary/cancel')
def cancel_summary(identifier:str):
    with summary_registry_lock:
        run=summary_runs.get(identifier)
        if not run:raise HTTPException(409,'此摘要不在当前会话运行。')
        with run['lock']:
            if run['state'] in ('queued','running','cancelling'):
                run['cancel_event'].set();run['state']='cancelling';save_summary(run)
    return lookup(identifier)

@app.get('/api/jobs/{identifier}/summary/export/{extension}')
def summary_export(identifier:str,extension:str):
    job=lookup(identifier)
    if job.get('summary_status')!='completed':raise HTTPException(409,'摘要未成功完成。')
    if extension not in ('md','json'):raise HTTPException(400,'未知摘要导出格式。')
    return FileResponse(project_folder(job)/f'summary.{extension}',filename=f'SoundQuill-summary-{identifier[:8]}.{extension}')

# The index and existing history remain in DATA; only newly imported projects
# use the selected storage root. No existing files are moved or deleted.
DEFAULT_DATA=DATA
storage_lock=threading.Lock()
def project_folder(job):
    return Path(job.get('storage_root',str(DATA)))/job['id']

def new_storage_root():
    with storage_lock:
        settings=DATA/'storage_settings.json'
        if settings.exists():directory=Path(json.loads(settings.read_text(encoding='utf-8'))['directory'])
        else:directory=Path('G:/SoundQuill_Data/v0.1.4') if os.name=='nt' and DATA==DEFAULT_DATA and not os.environ.get('SOUNDQUILL_DATA_DIR') and Path('G:/').is_dir() else DATA
        directory.mkdir(parents=True,exist_ok=True)
        return directory

@app.get('/api/settings/storage')
def storage_settings():
    return {'directory':str(new_storage_root()),'existing_history_unchanged':True,'index_directory':str(DATA)}

@app.post('/api/settings/storage')
def set_storage_settings(payload:dict):
    value=payload.get('directory')
    if not isinstance(value,str) or not value.strip() or len(value)>1000:raise HTTPException(400,'请选择有效的本地绝对目录。')
    directory=Path(value)
    if not directory.is_absolute() or value.startswith(('\\\\','//')):raise HTTPException(400,'仅支持本机绝对目录，不使用网络共享。')
    try:
        directory=directory.resolve();directory.mkdir(parents=True,exist_ok=True)
        probe=directory/('.soundquill-write-'+uuid.uuid4().hex)
        with probe.open('x') as file:file.write('')
        probe.unlink()
        with storage_lock:
            target=DATA/'storage_settings.json';temp=target.with_suffix('.tmp')
            temp.write_text(json.dumps({'directory':str(directory)},ensure_ascii=False),encoding='utf-8');temp.replace(target)
    except OSError:raise HTTPException(400,'目录不可写，原存储设置保持不变。')
    return storage_settings()

from .analysis import install_analysis
analysis_service=install_analysis(app,lambda:DATA,lookup,project_folder,gpu_lock)

if (ROOT/'dist').is_dir():
    app.mount('/',StaticFiles(directory=ROOT/'dist',html=True),name='frontend')
