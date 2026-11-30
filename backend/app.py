import asyncio
import io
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
import shutil
import logging
from datetime import datetime,timezone
from contextlib import asynccontextmanager
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, File, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from .config import ROOT, DATA, ASR_WORKER, runtime_config, runtime_config_state, runtime_config_path, worker_config_snapshot, binary, MODEL_MANIFEST, MODELS_ROOT, model_config_hints
from .initialization import RuntimeSetupError, available_engines
from .model_setup import install_model_routes
from .external_process import spawn
from .process_diagnostics import record as record_process
from .asr_process_observer import ObservedASR, asr_process_may_be_alive, close_exited_asr_handles, safe_tool_output
from .windows_asr_job import SuspendedASRProcess, OwnershipUnavailable
from .asr_session import ASRSessionPool, publish_session_progress, runtime_key, send_command, session_watch_stage
from .asr_checkpoint import atomic_json, read_json, file_sha, durable_count, cancel_attempt, ProgressWatchdog
from .transcript import normalize, render_srt, render_vtt
from .subtitle_layout import subtitle_layout, render_subtitle_srt, render_subtitle_vtt
from .media_integrity import prepare_audio,playback_media,AudioIntegrityError
from .audio_proxy import AudioProxyService
from .asr_options import boundary_policy,worker_boundary_args
from .file_records import native_source,copy_native_source,source_file_info
from .project_reads import ProjectReads, prepare_job_views

audio_proxy_service = AudioProxyService(binary)

ALLOWED = {'.mp4','.mkv','.mov','.mp3','.wav'}
ORIGINS = {'http://127.0.0.1:1420','http://localhost:1420','http://127.0.0.1:8765','tauri://localhost','http://tauri.localhost'}
if os.environ.get('SOUNDQUILL_ASR_TRIAL')=='20261017':ORIGINS.add('http://127.0.0.1:8766')
@asynccontextmanager
async def lifespan(app):
    asr_shutdown_requested.clear()
    asr_sessions.reopen()
    app.state.session_capability = secrets.token_urlsafe(32)
    analysis_service.recover()
    workflow_service.recover()
    reconcile_committed_asr_gates()
    # A stopped service cannot silently resume an earlier subprocess.
    with db() as con:
        prepare_job_views(con)
        rows = con.execute('SELECT id,metadata FROM jobs').fetchall()
        for identifier, metadata in rows:
            job = json.loads(metadata)
            if job.get('asr_exit_guard_pending') or job.get('asr_exit_unconfirmed'):
                unconfirmed_asr[identifier] = None  # Never reopen old PIDs.
                job['asr_exit_unconfirmed'] = True
            if job['state'] in ('queued', 'running', 'cancelling'):
                job.update(state='failed', stage='failed', exports=[], error=ASR_BLOCK_MESSAGE if job.get('asr_exit_unconfirmed') else '上次任务因服务中断而停止。原音轨和已保存检查点保留，可继续。')
                con.execute('UPDATE jobs SET metadata=? WHERE id=?', (json.dumps(job,ensure_ascii=False),identifier))
            if job.get('summary_status') in ('queued','running','cancelling'):
                job.update(summary_status='failed',summary=None,summary_error='上次摘要因服务中断而停止，请重新生成。')
                con.execute('UPDATE jobs SET metadata=? WHERE id=?',(json.dumps(job,ensure_ascii=False),identifier))
    yield
    asr_shutdown_requested.set()
    try:
        await asyncio.to_thread(asr_sessions.shutdown)
    except (OSError,RuntimeError):
        logging.getLogger('soundquill.asr').error('idle_asr_exit_unconfirmed')
    await asyncio.to_thread(audio_proxy_service.shutdown)
    await asyncio.to_thread(workflow_service.shutdown)
    await asyncio.to_thread(analysis_service.shutdown)
    await asyncio.to_thread(reader_service.shutdown)
    closing=list(jobs.values())+list(summary_runs.values())
    # Mark every cancellation intent before a historical marker write can fail.
    owners=[]
    for job in closing:
        with job['lock']:
            process=job.get('process')
            if not process and job.get('state') in ('completed','cancelled','failed'):continue
            job['cancel_event'].set()
            observer=getattr(process,'_soundquill_observer',None)
            if observer:
                observer.cancel_started=True
                retain_unconfirmed_asr(job,observer)
            owners.append((job,process))
    for job,process in owners:
        if process:
            observer=getattr(process,'_soundquill_observer',None)
            if job.get('state')=='failed' and observer and observer.cancel_started:
                recover_failed_asr_owner(job,observer,seconds=0,allow_shutdown=True)
            else:
                stop_owned(job,process,tree=job.get('process_stage')=='transcribing')
        elif job.get('state') in ('queued','running','cancelling'):
            try:cancel_attempt(job['folder'],job.get('asr_attempt_id'))
            except OSError:record_process(job['folder'],'transcribing','exit_unconfirmed',reason='state_error')
    for job in closing:
        thread = job.get('thread')
        if thread:
            await asyncio.to_thread(thread.join, 15)
    project_reads.close()
    app.state.session_capability = None

app = FastAPI(title='SoundQuill', version='1.3.4', lifespan=lifespan)

@app.exception_handler(sqlite3.OperationalError)
async def database_error(request, error):
    from fastapi.responses import JSONResponse
    full=getattr(error,'sqlite_errorcode',None)==getattr(sqlite3,'SQLITE_FULL',13) or str(error)=='database or disk is full'
    logging.getLogger('soundquill.storage').error('local_database_error code=%s route=%s utc=%s','storage_full' if full else 'database_unavailable',getattr(request.scope.get('route'),'path','local'),datetime.now(timezone.utc).isoformat())
    return JSONResponse({'code':'storage_full' if full else 'database_unavailable',
        'detail':'本地存储空间不足，未能保存；原始文件和此前已保存结果保留。' if full else '本地数据库暂不可用；已有内容保留。',
        'retryable':False},status_code=507 if full else 503)
DATA.mkdir(parents=True,exist_ok=True)
jobs = {}
jobs_registry_lock = threading.RLock()
summary_runs = {}
summary_registry_lock = threading.Lock()
LOCAL_SUMMARY_ENABLED=False
gpu_lock = threading.Lock()
unconfirmed_asr = {}  # Retain observed identities; failed cleanup is not release.
asr_gate_lock = threading.RLock()
asr_shutdown_requested = threading.Event()
asr_sessions = ASRSessionPool()
ASR_FAILED_RECOVERY_SECONDS = 30
ASR_ACTIVE_STATES = ('queued', 'running', 'cancelling')
ASR_CLEAR_REASON = 'user_confirmed_process_stopped'
ASR_CLEAR_BUSY = '当前仍有转写进程在运行，请先等待其退出后再解除锁定。'

def asr_gate_markers():
    markers = list((DATA / 'asr-gates').glob('*.json'))
    legacy = DATA / 'asr-exit-unconfirmed.json'
    if legacy.exists():
        markers.append(legacy)
    return markers

def user_cleared_gate(marker):
    return (isinstance(marker, dict) and marker.get('status') == 'user_cleared'
            and marker.get('reason') == ASR_CLEAR_REASON and bool(marker.get('cleared_at'))
            and isinstance(marker.get('job_id'), str) and isinstance(marker.get('attempt_id'), str)
            and bool(re.fullmatch('[0-9a-f]{32}', marker['attempt_id'])))

def resolved_gate(marker):
    return user_cleared_gate(marker) or verified_gate(marker)

def verified_gate(marker):
    """Only an immutable proof plus its committed attempt digest resolves audit."""
    if not isinstance(marker,dict) or marker.get('status')!='verified':return False
    identifier=marker.get('job_id');attempt=marker.get('attempt_id');digest=marker.get('proof_sha256')
    if not isinstance(attempt,str) or not re.fullmatch('[0-9a-f]{32}',attempt):return False
    try:
        with db() as con:
            row=con.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()
            if not row:
                row=con.execute('SELECT metadata FROM deleted_asr_proofs WHERE id=?',(identifier,)).fetchone()
        if not row:return False
        public=json.loads(row[0])
        if public.get('asr_verified_attempts',{}).get(attempt)!=digest:return False
        path=project_folder(public)/'asr-attempts'/attempt/'exit-proof.json'
        proof=read_json(path)
        return bool(file_sha(path)==digest and proof.get('job_id')==identifier and proof.get('attempt_id')==attempt and
                    proof.get('evidence',{}).get('tree_complete') and proof['evidence'].get('all_observed_exited') and
                    proof['evidence'].get('job',{}).get('active_processes')==0)
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):return False

def reconcile_committed_asr_gates():
    """Replay only already-committed immutable proofs; never reopen old PIDs."""
    with asr_gate_lock:
        for path in asr_gate_markers():
            marker=read_json(path) or {}
            if not isinstance(marker,dict) or marker.get('status')!='pending':continue
            try:
                with db() as con:row=con.execute('SELECT metadata FROM jobs WHERE id=?',(marker.get('job_id'),)).fetchone()
                public=json.loads(row[0]) if row else {}
                digest=public.get('asr_verified_attempts',{}).get(marker.get('attempt_id'))
                proposed={**marker,'status':'verified','reason':'owned_scope_exit_verified','proof_sha256':digest}
                if digest and verified_gate(proposed):
                    attempt=marker['attempt_id'];identifier=marker['job_id']
                    # A failed audit write may have caused outer error handling
                    # to re-save pending flags. Resolve only the same current
                    # attempt whose complete proof was already committed.
                    with db() as con:
                        row=con.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()
                        current=json.loads(row[0]) if row else {}
                        if current.get('asr_attempt_id')==attempt and current.get('asr_verified_attempts',{}).get(attempt)==digest:
                            current.update(asr_exit_guard_pending=False,asr_exit_unconfirmed=False)
                            proof=read_json(project_folder(current)/'asr-attempts'/attempt/'exit-proof.json') or {}
                            if (proof.get('cancel_requested') and not current.get('asr_failed_terminal_attempts',{}).get(attempt) and
                                current.get('asr_failed_recovery_attempts',{}).get(attempt)!=digest and
                                current.get('state') in ('failed','cancelling','running')):
                                current.update(state='cancelled',stage='cancelled',error=None,exports=[])
                            con.execute("UPDATE jobs SET metadata=? WHERE id=? AND json_extract(metadata,'$.asr_attempt_id')=?",
                                (json.dumps(current,ensure_ascii=False),identifier,attempt))
                    atomic_json(path,proposed)
            except (OSError,ValueError,TypeError,sqlite3.Error):continue

def asr_blocked():
    with asr_gate_lock:return _asr_blocked()

def _asr_blocked():
    if asr_sessions.retirement_failed:return True
    if unconfirmed_asr:return True
    try:
        if any(not resolved_gate(read_json(path)) for path in asr_gate_markers()):return True
        with db() as con:
            rows=con.execute("SELECT id,json_extract(metadata,'$.asr_exit_unconfirmed') FROM jobs WHERE json_extract(metadata,'$.asr_exit_guard_pending')=1 OR json_extract(metadata,'$.asr_exit_unconfirmed')=1").fetchall()
        for identifier,unconfirmed in rows:
            owner=jobs.get(identifier,{})
            process=owner.get('process');observer=getattr(process,'_soundquill_observer',None)
            managed=owner.get('state') in ('running','cancelling') and observer and not observer.closed and not observer.cancel_started and bool(observer.objects)
            if unconfirmed or not managed:return True
        return False
    except (OSError,sqlite3.Error):
        return True  # Durable ownership cannot be read; do not start a worker.

def retain_unconfirmed_asr(job, observer):
    with asr_gate_lock:
        if getattr(observer,'exit_verified',False):return
        unconfirmed_asr[job.get('id', observer.attempt_id)] = observer
        job['asr_exit_guard_pending']=True
        job['asr_exit_unconfirmed']=True
        # A restart cannot silently erase incomplete lifecycle evidence. No
        # private path, argv, configuration or transcript is stored here.
        try:
            marker={'reason':'process_scope_unconfirmed','status':'pending','job_id':job.get('id',observer.attempt_id),'attempt_id':observer.attempt_id}
            directory=DATA/'asr-gates';directory.mkdir(parents=True,exist_ok=True)
            atomic_json(directory/(observer.attempt_id+'.json'),marker)
            legacy=DATA/'asr-exit-unconfirmed.json'
            previous=read_json(legacy) if legacy.exists() else None
            if not legacy.exists() or isinstance(previous,dict) and (previous.get('attempt_id')==observer.attempt_id or resolved_gate(previous)):
                atomic_json(legacy,marker)
        except OSError:
            job['asr_gate_marker_write_failed']=True
            observer.event('gate_marker_error',category='write_failed')
            # Pre-spawn pending guard already committed to SQLite. Its durable
            # row is independently consulted on restart, even without marker.

ASR_BLOCK_MESSAGE='先前转写的进程退出范围未确认，已阻止新转写与继续任务；检查点保留，需先核验所属进程。'

def stop_owned(job,process,tree=False,cancelled=None):
    with asr_gate_lock:return _stop_owned(job,process,tree,cancelled)

def _stop_owned(job,process,tree=False,cancelled=None):
    observer=getattr(process,'_soundquill_observer',None)
    if observer and getattr(process,'scope',None) and job.get('asr_attempt_id')!=observer.attempt_id:return False
    if observer and getattr(observer,'exit_verified',False):return release_asr_owner(job,observer,cancelled=job['cancel_event'].is_set())
    if tree and observer:
        observer.cancel_started=True
        retain_unconfirmed_asr(job,observer)  # Intent precedes any fallible I/O.
    try:
        cancel_attempt(job['folder'],job.get('asr_attempt_id'))
        if observer:observer.event('cancel_lease_written')
    except OSError:
        if not observer:raise
        job['asr_cancel_lease_write_failed']=True
        observer.event('cancel_lease_error',category='write_failed')
    command_pipe=getattr(process,'asr_command_pipe',None)
    if command_pipe is not None:command_pipe.close()
    confirmed=terminate_owned(process,tree=tree)
    if command_pipe is not None:
        record_process(job['folder'],'transcribing','exited' if confirmed else 'exit_unconfirmed',
                       pid=process.pid,exit_code=process.returncode,
                       reason='cancelled' if job['cancel_event'].is_set() else 'session_stopped')
    if observer and getattr(observer,'tool_failed',False) and job['cancel_event'].is_set() and cancelled is not False:
        return False  # A refused stop remains failed, even if the scope drains.
    if confirmed and observer and getattr(process,'scope',None):
        outcome=job['cancel_event'].is_set() if cancelled is None else cancelled
        return release_asr_owner(job,observer,cancelled=outcome)
    return confirmed

def release_asr_owner(job,observer,cancelled=False,preserve_failed=False):
    """Resolve only this live attempt, never an old unknown PID/anonymous job."""
    with asr_gate_lock:
        if job.get('asr_attempt_id')!=observer.attempt_id:return False
        if getattr(observer,'exit_verified',False):
            return bool(job.get('id')==getattr(observer,'verified_job_id',None) and
                job.get('asr_verified_attempts',{}).get(observer.attempt_id)==getattr(observer,'proof_digest',None) and
                job.get('process') in (None,observer.process))
        if job.get('process') is not observer.process:return False
        if preserve_failed and job.get('state')!='failed':return False
        retained=unconfirmed_asr.get(job['id'])
        if retained is not None and retained is not observer:return False
        evidence=observer.evidence()
        if not evidence.get('tree_complete') or not evidence.get('all_observed_exited') or evidence.get('issues'):return False
        attempt=observer.attempt_id
        marker={'status':'pending','reason':'process_scope_unconfirmed','job_id':job['id'],'attempt_id':attempt}
        audit=DATA/'asr-gates'/(attempt+'.json')
        proof_path=job['folder']/'asr-attempts'/attempt/'exit-proof.json'
        proof={'version':1,'job_id':job['id'],'attempt_id':attempt,'cancel_requested':bool(cancelled),
               'cancel_request_observed':job['cancel_event'].is_set(),'evidence':evidence}
        try:
            audit.parent.mkdir(parents=True,exist_ok=True)
            atomic_json(audit,marker)  # Restart-safe pending audit before any release.
            if proof_path.exists():
                saved=read_json(proof_path) or {}
                old=saved.get('evidence',{})
                root=lambda value:next((item for item in value.get('objects',[]) if item['pid']==observer.process.pid),None)
                if saved.get('job_id')!=job['id'] or saved.get('attempt_id')!=attempt or not old.get('tree_complete') or \
                    not old.get('all_observed_exited') or old.get('issues') or old.get('job')!=evidence.get('job') or root(old)!=root(evidence):
                    raise ValueError('immutable_proof_conflict')
                cancelled=bool(saved.get('cancel_requested'))  # Preserve the first adjudicated outcome.
            else:
                atomic_json(proof_path,proof)
            digest=file_sha(proof_path)
            public={k:v for k,v in job.items() if k not in ('cancel_event','process','folder','lock','thread')}
            public.update(asr_exit_guard_pending=False,asr_exit_unconfirmed=False,
                          asr_exit_proof_sha256=digest,asr_exit_scope=evidence['scope'])
            with db() as con:
                row=con.execute('SELECT metadata FROM jobs WHERE id=?',(job['id'],)).fetchone()
                prior=json.loads(row[0]) if row else {}
                already_committed=prior.get('asr_verified_attempts',{}).get(attempt)==digest
                if prior.get('asr_attempt_id')!=attempt or not (prior.get('asr_exit_guard_pending') or already_committed):
                    raise ValueError('durable_attempt_mismatch')
                preserve_failed=preserve_failed or bool(prior.get('asr_failed_terminal_attempts',{}).get(attempt))
                if preserve_failed:
                    if prior.get('state')!='failed' or not prior.get('asr_failed_terminal_attempts',{}).get(attempt) or job.get('state')!='failed':
                        raise ValueError('durable_failed_outcome_missing')
                    public.update(state='failed',stage=prior['stage'],error=prior.get('error'),exports=prior.get('exports',[]))
                elif cancelled:public.update(state='cancelled',stage='cancelled',error=None,exports=[])
                public['asr_verified_attempts']={**prior.get('asr_verified_attempts',{}),attempt:digest}
                if preserve_failed:
                    public['asr_failed_recovery_attempts']={**prior.get('asr_failed_recovery_attempts',{}),attempt:digest}
                cursor=con.execute("UPDATE jobs SET metadata=? WHERE id=? AND json_extract(metadata,'$.asr_attempt_id')=?",
                    (json.dumps(public,ensure_ascii=False),job['id'],attempt))
                if cursor.rowcount!=1:raise ValueError('durable_attempt_mismatch')
            # Retain committed identity through any later audit write failure.
            job['asr_verified_attempts']=public['asr_verified_attempts']
            if preserve_failed:job['asr_failed_recovery_attempts']=public['asr_failed_recovery_attempts']
            job['asr_exit_proof_sha256']=digest
            marker.update(status='verified',reason='owned_scope_exit_verified',proof_sha256=digest)
            atomic_json(audit,marker)
            legacy=DATA/'asr-exit-unconfirmed.json'
            if legacy.exists() and (read_json(legacy) or {}).get('attempt_id')==attempt:atomic_json(legacy,marker)
        except (OSError,ValueError,TypeError,sqlite3.Error):
            retain_unconfirmed_asr(job,observer)
            observer.event('exit_proof_commit_failed',category='durable_release_failed')
            return False
        job.update(public)
        if unconfirmed_asr.get(job['id']) is observer:unconfirmed_asr.pop(job['id'])
        observer.event('owned_scope_exit_verified',**evidence)
        observer.verified_job_id=job['id'];observer.proof_digest=digest;observer.exit_verified=True
        observer.close()
        observer.process.close_owned()
        job['process']=None;job['process_stage']=None
        return True

def finish_asr_owner(job,close=True):
    process=job.get('process');observer=getattr(process,'_soundquill_observer',None)
    if getattr(process,'asr_command_pipe',None) is not None and not close:
        if observer.ready_for_idle():
            return True
        stop_owned(job,process,tree=True,cancelled=False)
        return False
    if observer and not observer.cancel_started:
        evidence=observer.evidence()
        if getattr(process,'scope',None):
            if not evidence.get('tree_complete'):
                # Launcher exit can precede child interpreter teardown. Keep
                # ownership/GPU and wait read-only before requesting any stop.
                evidence=observer.wait_observed(2)
            if not evidence.get('tree_complete'):
                stopped=stop_owned(job,process,tree=True,cancelled=False)
                job['asr_finish_error']=('转写正常收尾未在限定时间确认，结果未发布；所属进程随后已确认退出，可继续或新建任务。'
                    if stopped else asr_cancel_error(process))
                return False
            if close:return release_asr_owner(job,observer)
            return True
        if not evidence['worker_identity_bound'] or not evidence['all_observed_exited'] or evidence['issues']:
            stop_owned(job,process,tree=True)
            return False
        observer.event('normal_observed_exit_verified',**evidence)
        if close:
            observer.close();job['process']=None;job['process_stage']=None
            job['asr_exit_guard_pending']=False
    return not (observer and observer.cancel_started)

def recover_failed_asr_owner(job,observer,seconds=ASR_FAILED_RECOVERY_SECONDS,allow_shutdown=False):
    """Bounded read-only drain of this session's retained failed owner only.

    No stop call, old PID reopening or persisted-JSON ownership reconstruction.
    The existing job thread owns the window; no background retry loop survives it.
    Lock order is job -> gate -> observer, matching publication/cancellation.
    """
    deadline=time.monotonic()+min(ASR_FAILED_RECOVERY_SECONDS,max(0,seconds))
    while True:
        with job['lock']:
            with asr_gate_lock:
                if (jobs.get(job.get('id')) is not job or job.get('state')!='failed' or
                    job.get('process') is not observer.process or observer.closed or
                    job.get('asr_attempt_id')!=observer.attempt_id or
                    unconfirmed_asr.get(job.get('id')) is not observer or
                    not getattr(observer.process,'scope',None) or not observer.cancel_started):
                    return False
                if asr_shutdown_requested.is_set() and not allow_shutdown:return False
                if allow_shutdown:
                    if getattr(observer,'failed_recovery_shutdown_checked',False):return False
                    observer.failed_recovery_shutdown_checked=True
                # One window per retained owner: callers cannot renew the budget.
                first_check=not hasattr(observer,'failed_recovery_deadline')
                if first_check:
                    observer.failed_recovery_deadline=deadline
                    observer.event('failed_owner_readonly_recovery_started',window_seconds=min(ASR_FAILED_RECOVERY_SECONDS,max(0,seconds)))
                # Shutdown may inspect once inside the original unexpired window.
                deadline=observer.failed_recovery_deadline if allow_shutdown else min(deadline,observer.failed_recovery_deadline)
                if getattr(observer,'failed_recovery_expired',False):return False
                if not first_check and time.monotonic()>=deadline:
                    observer.failed_recovery_expired=True
                    observer.event('failed_owner_readonly_recovery_finished',reason='deadline')
                    return False
                observer.observe()
                evidence=observer.evidence()
                if evidence.get('tree_complete') and evidence.get('all_observed_exited') and not evidence.get('issues'):
                    if release_asr_owner(job,observer,cancelled=False,preserve_failed=True):
                        # Keep state/error, original lease and denial journal intact.
                        observer.event('failed_owner_recovered_without_state_change',state='failed')
                        return True
                if time.monotonic()>=deadline or asr_shutdown_requested.is_set():
                    if time.monotonic()>=deadline:observer.failed_recovery_expired=True
                    observer.event('failed_owner_readonly_recovery_finished',reason='shutdown' if asr_shutdown_requested.is_set() else 'deadline',**evidence)
                    return False
        # Wait outside all locks. Shutdown wakes the finite window immediately.
        asr_shutdown_requested.wait(min(.05,max(0,deadline-time.monotonic())))

def asr_cancel_error(process, timeout=False):
    observer = getattr(process, '_soundquill_observer', None)
    action = '转写超时' if timeout else '已请求取消转写'
    if observer and getattr(observer,'tool_failed',False):action+='，进程终止请求失败（原工具记录保留）'
    if observer and getattr(observer,'exit_verified',False):
        return f'{action}；本次所属进程已确认退出，本次门禁已解除；检查点已保留。'
    evidence = observer.evidence() if observer else {}
    if evidence.get('tree_complete'):
        return f'{action}；本次所属进程已确认退出，但退出证明及门禁的提交未完成。新转写与继续任务已阻止；检查点已保留。'
    observed = ('已观察且身份匹配的进程均已退出' if evidence.get('all_observed_exited') and
                evidence.get('worker_identity_bound') else '仍有进程存活或身份、退出状态未知')
    return f'{action}；{observed}，完整进程树退出未确认。新转写与继续任务已阻止；检查点已保留。'

def asr_recovery_view(public):
    """Response-only state: never observes processes or changes any safety gate."""
    attempt=public.get('asr_attempt_id')
    if public.get('state')!='failed' or not (attempt or public.get('asr_exit_unconfirmed') or
            public.get('asr_exit_guard_pending') or public.get('asr_recovery_cleared_at')):return None
    with asr_gate_lock:
        try:
            with db() as con:row=con.execute('SELECT metadata FROM jobs WHERE id=?',(public.get('id'),)).fetchone()
            current=json.loads(row[0]) if row else {}
            if not isinstance(current,dict) or current.get('asr_attempt_id')!=attempt:
                return {'status':'unconfirmed','scope_resolved':False,'can_start_new_task':False,'poll_remaining_ms':0}
        except (OSError,ValueError,TypeError,sqlite3.Error):
            return {'status':'unconfirmed','scope_resolved':False,'can_start_new_task':False,'poll_remaining_ms':0}
        cleared_at=public.get('asr_recovery_cleared_at')
        if cleared_at and cleared_at==current.get('asr_recovery_cleared_at') and not any(
            row.get(flag) for row in (public,current) for flag in ('asr_exit_guard_pending','asr_exit_unconfirmed')):
            allowed=not _asr_blocked()
            return {'status':'user_cleared' if allowed else 'resolved_blocked','scope_resolved':True,
                'can_start_new_task':allowed,'cleared_at':cleared_at,'poll_remaining_ms':0}
        if not isinstance(attempt,str) or not re.fullmatch('[0-9a-f]{32}',attempt):
            return {'status':'unconfirmed','scope_resolved':False,'can_start_new_task':False,'poll_remaining_ms':0}
        digest=public.get('asr_exit_proof_sha256')
        audit=read_json(DATA/'asr-gates'/(attempt+'.json')) or {}
        legacy=read_json(DATA/'asr-exit-unconfirmed.json') or {}
        audit=audit if isinstance(audit,dict) else {}
        legacy=legacy if isinstance(legacy,dict) else {}
        verified=public.get('asr_verified_attempts');verified=verified if isinstance(verified,dict) else {}
        resolved=bool(digest and not public.get('asr_exit_guard_pending') and not public.get('asr_exit_unconfirmed') and
            not current.get('asr_exit_guard_pending') and not current.get('asr_exit_unconfirmed') and
            current.get('asr_exit_proof_sha256')==digest and
            verified.get(attempt)==digest and audit.get('job_id')==public.get('id') and
            audit.get('attempt_id')==attempt and audit.get('proof_sha256')==digest and verified_gate(audit) and
            (legacy.get('attempt_id')!=attempt or verified_gate(legacy)))
        if resolved:
            allowed=not _asr_blocked()
            return {'status':'resolved' if allowed else 'resolved_blocked','scope_resolved':True,
                'can_start_new_task':allowed,'proof_sha256':digest,'poll_remaining_ms':0}
        owner=jobs.get(public.get('id'));observer=unconfirmed_asr.get(public.get('id'))
        managed=bool(owner and observer and owner.get('process') is getattr(observer,'process',None) and
            isinstance(observer,ObservedASR) and owner.get('asr_attempt_id')==attempt and observer.attempt_id==attempt and not observer.closed and
            observer.cancel_started and getattr(observer.process,'scope',None) and not asr_shutdown_requested.is_set() and
            not getattr(observer,'failed_recovery_expired',False) and owner.get('thread') and owner['thread'].is_alive())
        remaining=max(0,min(30,getattr(observer,'failed_recovery_deadline',time.monotonic()+30)-time.monotonic())) if managed else 0
        return {'status':'checking' if remaining>0 else 'unconfirmed','scope_resolved':False,
            'can_start_new_task':False,'poll_remaining_ms':round(remaining*1000)}

def db():
    con = sqlite3.connect(DATA/'soundquill.sqlite3')
    con.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, metadata TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS deleted_file_records (id TEXT PRIMARY KEY)')
    con.execute('CREATE TABLE IF NOT EXISTS deleted_asr_proofs (id TEXT PRIMARY KEY, metadata TEXT NOT NULL)')
    return con

def public_job(job):
    public=job.copy()
    for key in ('cancel_event','process','folder','lock','thread'):public.pop(key,None)
    if job.get('state')=='failed' and job.get('asr_attempt_id'):
        public['asr_failed_terminal_attempts']={**job.get('asr_failed_terminal_attempts',{}),job['asr_attempt_id']:True}
    return public

project_reads=ProjectReads(lambda:DATA,lambda:jobs,asr_gate_lock,public_job)

def save(job):
    with asr_gate_lock:
        public=public_job(job)
        with db() as con:
            saved=con.execute('INSERT OR REPLACE INTO jobs SELECT ?,? WHERE NOT EXISTS (SELECT 1 FROM deleted_file_records WHERE id=?)',
                (job['id'],json.dumps(public,ensure_ascii=False),job['id']))
            if not saved.rowcount:raise HTTPException(404,'此任务记录已移除。')
        project_reads.published(job)
        if 'asr_failed_terminal_attempts' in public:job['asr_failed_terminal_attempts']=public['asr_failed_terminal_attempts']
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

def terminate_owned(process,tree=False):
    if tree and os.name=='nt':
        observer = getattr(process, '_soundquill_observer', None)
        process._soundquill_tree_unconfirmed = True
        if observer is None:
            return False  # No identity proof: no discovered PID or fallback kill.
        with observer.lock:
            observer.cancel_started = True
            observer.event('cancel_observation_started')
            persistent=bool(getattr(process,'asr_command_pipe',None) is not None and process.scope.assigned)
            evidence = observer.wait_observed(.1 if persistent else 1)
            if persistent and not evidence['tree_complete'] and not observer.tool_attempted:
                group=evidence.get('job',{})
                identity=any(item['pid']==process.pid for item in evidence['objects'])
                if identity and group.get('assigned_before_resume') and group.get('kill_on_backend_exit'):
                    observer.tool_attempted=True
                    observer.event('job_termination_started')
                    try:
                        process.scope.terminate_owned_group()
                        observer.event('job_termination_returned')
                    except OSError as error:
                        observer.tool_failed=True
                        observer.event('job_termination_error',winerror=getattr(error,'winerror',None),
                                       errno=getattr(error,'errno',None))
            elif not persistent and not evidence['all_observed_exited'] and observer.live_launcher() and not observer.tool_attempted:
                observer.tool_attempted = True
                observer.event('taskkill_started')
                try:
                    result = subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
                    if result.returncode!=0:observer.tool_failed=True
                    out_category, out_text, out_size = safe_tool_output(result.stdout)
                    err_category, err_text, err_size = safe_tool_output(result.stderr)
                    observer.event('taskkill_returned', return_code=result.returncode,
                        stdout_category=out_category, safe_stdout=out_text, stdout_bytes=out_size,
                        stderr_category=err_category, safe_stderr=err_text, stderr_bytes=err_size)
                except subprocess.TimeoutExpired:
                    observer.tool_failed=True
                    observer.event('taskkill_error', category='tool_timeout')
                except OSError as error:
                    observer.tool_failed=True
                    observer.event('taskkill_error', category='tool_start_failed',
                        winerror=getattr(error,'winerror',None), errno=getattr(error,'errno',None))
            evidence = observer.wait_observed(2)
            process.poll()
            observer.event('cancel_observation_finished', **evidence)
            confirmed=bool(evidence.get('tree_complete'))
            process._soundquill_tree_unconfirmed=not confirmed
            return confirmed  # CLI success alone remains insufficient.
    tree_confirmed=not getattr(process,'_soundquill_tree_unconfirmed',False)
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)
    process._soundquill_tree_unconfirmed=not tree_confirmed
    return tree_confirmed

def attach_asr_owner(job,process):
    stage='transcribing'
    previous=getattr(process,'_soundquill_observer',None)
    process._soundquill_observer=None
    try:
        observer=ObservedASR(process,job['folder'],job['asr_attempt_id'])
        process._soundquill_observer=observer
        if previous is not None and previous is not observer:previous.close()
        if getattr(process,'scope',None):
            boundary=observer.evidence()
            job['asr_owner']={'version':1,'attempt_id':job['asr_attempt_id'],
                'method':'anonymous_job_before_user_code','root':boundary['objects'],
                'job':boundary.get('job'),'created_suspended':True}
        return observer
    except Exception:
        if previous is not None and process._soundquill_observer is None:previous.close()
        job['cancel_event'].set();job['asr_exit_unconfirmed']=True
        with asr_gate_lock:unconfirmed_asr[job.get('id',job['asr_attempt_id'])]=process
        try:cancel_attempt(job['folder'],job['asr_attempt_id'])
        except OSError:job['asr_cancel_lease_write_failed']=True
        record_process(job['folder'],stage,'exit_unconfirmed',pid=process.pid,reason='state_error')
        raise RuntimeError('本次转写进程身份核验未建立；退出范围未知，新转写与继续任务已阻止，检查点保留。') from None


def launch_asr_session(command,cache):
    read_fd, write_fd=os.pipe()
    writer=os.fdopen(write_fd,'wb')
    try:
        environment=os.environ.copy()
        environment.pop('PYTHONPATH',None)
        with os.fdopen(read_fd,'rb') as reader, open(os.devnull,'wb') as sink:
            process=spawn([*command,'--session','--session-cache',str(cache)],external=True,
                process_factory=partial(SuspendedASRProcess,persistent=True),
                stdout=sink,stderr=subprocess.STDOUT,stdin=reader,env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW)
    except BaseException:
        writer.close()
        raise
    process.asr_command_pipe=writer
    return process


def run_asr_session(job,command,persist):
    from .trial_engine import engine_fields
    from .initialization import validated_config

    attempt=job['asr_attempt_id']
    stage='transcribing'
    arguments=list(command[3:])
    config_index=arguments.index('--config')+1
    config=engine_fields(validated_config(arguments[config_index]))
    provider=arguments[arguments.index('--provider')+1]
    output=Path(arguments[arguments.index('--output')+1])
    log_path=output.with_name('transcribing.log')
    result_path=output.with_name('session-result.json')
    key=runtime_key(config,provider)
    config_path=output.with_name('session-runtime.json')
    atomic_json(config_path,config)
    arguments[config_index]=str(config_path)
    with job['lock']:
        if job['cancel_event'].is_set() or asr_shutdown_requested.is_set():
            raise InterruptedError('已取消')
        job.pop('asr_finish_error',None)
        job.update(stage='starting_worker',asr_exit_guard_pending=True,worker_reused=False)
        persist(job)
        record_process(job['folder'],stage,'creating')
        try:
            process=asr_sessions.checkout(key)
            reused=process is not None
            if not reused:
                process=launch_asr_session([config['asr_python'],*command[1:3]],DATA/'asr-worker-cache')
                process.asr_runtime_key=key
        except Exception:
            # Checkout failure leaves any idle owner in the pool's gate.
            job['asr_exit_guard_pending']=False
            persist(job)
            record_process(job['folder'],stage,'launch_failed',reason='spawn_error')
            raise
        job.update(process=process,process_stage=stage)
        observer=attach_asr_owner(job,process)
        record_process(job['folder'],stage,'created',pid=process.pid)
        job['stage']=stage
        persist(job)
        boundary=observer.evidence()
        observer.event('owned_session_reused' if reused else 'owned_suspended_launch',**boundary)
        if process.launch_error or boundary['issues'] or job['cancel_event'].is_set():
            if not stop_owned(job,process,tree=True):raise RuntimeError(asr_cancel_error(process))
            if job['cancel_event'].is_set():raise InterruptedError('已取消')
            raise RuntimeError('转写启动边界未就绪；本次所属进程已确认退出。')
        if not reused:
            process.resume_owned()
            observer.event('owned_primary_thread_resumed',previous_suspend_count=1)
        send_command(process,arguments)
    watchdog=ProgressWatchdog(time.monotonic(),attempt)
    progress=None
    while True:
        if job['cancel_event'].is_set():
            raise InterruptedError('已取消')
        observer.observe()
        result=read_json(result_path)
        # A ready acknowledgement follows the worker's final progress write.
        if provider=='nano':
            progress=publish_session_progress(output,job['folder'],attempt,progress)
        if process.poll() is not None:
            text=log_path.read_text(encoding='utf-8',errors='replace')[-2000:] if log_path.is_file() else ''
            raise RuntimeError(f'本地转写工作器已退出（{process.returncode}）。{text}')
        if isinstance(result,dict) and result.get('attempt_id')==attempt:
            job['worker_reused']=result['worker_reused']
            job['worker_load_count']=result['load_count']
            observer.event('session_attempt_ready',worker_reused=job['worker_reused'],
                           load_count=job['worker_load_count'])
            record_process(job['folder'],stage,'attempt_ready',pid=process.pid)
            return log_path
        watchdog.observe(time.monotonic(),session_watch_stage(output,job['folder'],attempt),
                         progress or read_json(job['folder']/'asr_progress.json'))
        job['cancel_event'].wait(.1)


def publish_asr_session(job,process):
    observer=process._soundquill_observer
    with asr_gate_lock:
        job['asr_exit_guard_pending']=False
        try:
            save(job)
        except Exception:
            job['asr_exit_guard_pending']=True
            raise
        observer.create_event_directory=False
        job['process']=None
        job['process_stage']=None
        observer.event('session_attempt_published')
        try:
            asr_sessions.park(process)
        except (OSError,RuntimeError):
            observer.event('session_idle_exit_unconfirmed')


def consume_stdout(process,consumer):
    result=Future()
    def read():
        try:
            with io.TextIOWrapper(process.stdout,encoding='utf-8') as lines:
                result.set_result(consumer(lines))
        except Exception as error:
            result.set_exception(error)
    thread=threading.Thread(target=read,daemon=True)
    thread.start()
    return result,thread


def run_process(job, command, stage, timeout=300, persist=None, *, stdout_consumer=None):
    if (stage=='transcribing' and os.name=='nt' and job.get('asr_attempt_id') and
            len(command)>3 and Path(command[2])==ASR_WORKER and command[3]=='--config'):
        return run_asr_session(job,command,persist or save)
    log_root=job['folder']
    if stage=='transcribing' and job.get('asr_attempt_id'):
        log_root=job['folder']/'asr-attempts'/job['asr_attempt_id']
        log_root.mkdir(parents=True,exist_ok=True)
    log_path = log_root/f'{stage}.log'
    with log_path.open('wb') as log:
        child_env = os.environ.copy()
        if stage == 'transcribing':
            child_env.pop('PYTHONPATH', None)  # Keep the previously verified ASR environment intact.
        with job['lock']:
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
            if stage=='transcribing' and job.get('asr_attempt_id'):
                job.pop('asr_finish_error',None)  # Never reuse another attempt's gate message.
            job['stage'] = 'starting_worker' if stage == 'transcribing' else stage
            if stage=='transcribing' and os.name=='nt' and job.get('asr_attempt_id'):
                job['asr_exit_guard_pending']=True
            (persist or save)(job)
            record_process(job['folder'], stage, 'creating')
            try:
                factory=SuspendedASRProcess if stage=='transcribing' and os.name=='nt' and job.get('asr_attempt_id') else None
                process = spawn(command, external=stdout_consumer is not None or stage in ('probing','extracting','transcribing'),
                                           stdout=subprocess.PIPE if stdout_consumer else log,
                                           stderr=log if stdout_consumer else subprocess.STDOUT, env=child_env,
                                           process_factory=factory,
                                           stdin=subprocess.DEVNULL if stage == 'transcribing' else None,
                                           creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            except Exception as error:
                # External spawn can raise after child creation (e.g. DLL
                # boundary restoration). Exception alone is not no-child proof.
                if isinstance(error,OwnershipUnavailable) or not (stage=='transcribing' and os.name=='nt' and job.get('asr_attempt_id')):
                    job['asr_exit_guard_pending']=False
                (persist or save)(job)
                record_process(job['folder'], stage, 'launch_failed', reason='spawn_error')
                raise
            job['process'] = process
            job['process_stage'] = stage
            if stage=='transcribing' and os.name=='nt' and job.get('asr_attempt_id'):
                observer=attach_asr_owner(job,process)
            record_process(job['folder'], stage, 'created', pid=process.pid)
            job['stage'] = stage
            try:
                (persist or save)(job)
                if getattr(process,'scope',None):
                    observer=process._soundquill_observer
                    observer.event('owned_suspended_launch',launch_error=process.launch_error,
                                   winerror=process.launch_winerror,**observer.evidence())
                    if process.launch_error or observer.evidence()['issues'] or job['cancel_event'].is_set():
                        if not stop_owned(job,process,tree=True):raise RuntimeError(asr_cancel_error(process))
                        if job['cancel_event'].is_set():raise InterruptedError('已取消')
                        raise RuntimeError('转写启动边界未就绪，未执行 worker；本次所属进程已确认退出。')
                    process.resume_owned()
                    observer.event('owned_primary_thread_resumed',previous_suspend_count=1)
            except Exception:
                stop_owned(job,process,tree=stage=='transcribing')
                record_process(job['folder'], stage, 'exit_unconfirmed' if getattr(process,'_soundquill_tree_unconfirmed',False) else 'exited', pid=process.pid,
                               exit_code=process.returncode, reason='state_error')
                observer=getattr(process,'_soundquill_observer',None)
                if observer and observer.cancel_started and not getattr(observer,'exit_verified',False):
                    retain_unconfirmed_asr(job,observer)
                else:
                    job['process'] = None
                    job['process_stage'] = None
                    if observer:observer.close()
                raise
        start = time.monotonic()
        watchdog=ProgressWatchdog(start,job.get('asr_attempt_id')) if stage=='transcribing' and timeout is None else None
        exit_reason = 'normal_exit'
        stream,reader=consume_stdout(process,stdout_consumer) if stdout_consumer else (None,None)
        try:
            while process.poll() is None or stream is not None and not stream.done():
                observer=getattr(process,'_soundquill_observer',None)
                if observer:observer.observe()
                if job['cancel_event'].is_set():
                    exit_reason = 'cancel_requested'
                    if stop_owned(job,process,tree=stage=='transcribing') is False:
                        raise RuntimeError(asr_cancel_error(process))
                    exit_reason = 'cancelled'
                    raise InterruptedError('已取消')
                if stream is not None and stream.done() and stream.exception() is not None:
                    exit_reason='invalid_stdout'
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    stream.result()
                if watchdog is not None:
                    try:
                        watchdog.observe(time.monotonic(),read_json(job['folder']/'asr_stage.json'),
                                         read_json(job['folder']/'asr_progress.json'))
                    except TimeoutError:
                        exit_reason='timeout'
                        if stop_owned(job,process,tree=True,cancelled=False) is False:
                            raise RuntimeError(asr_cancel_error(process,timeout=True))
                        raise
                elif timeout is not None and time.monotonic()-start > timeout:
                    exit_reason = 'timeout'
                    if stage=='transcribing':
                        if stop_owned(job,process,tree=True,cancelled=False) is False:
                            raise RuntimeError(asr_cancel_error(process,timeout=True))
                    else:
                        process.kill()
                        process.wait()
                    raise TimeoutError(f'{stage}超时，任务已停止。')
                time.sleep(0.1)
            if job['cancel_event'].is_set():
                exit_reason = 'cancel_requested'
                if stage=='transcribing' and stop_owned(job,process,tree=True) is False:
                    raise RuntimeError(asr_cancel_error(process))
                exit_reason = 'cancelled'
                raise InterruptedError('已取消')
            if process.returncode != 0:
                exit_reason = 'nonzero_exit'
                message = log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
                raise RuntimeError(f'{stage}失败：{message}')
            if stream is not None:
                result=stream.result()
                log.write((json.dumps(result,ensure_ascii=False)+'\n').encode('utf-8'))
                return result
        finally:
            if reader is not None:
                reader.join(timeout=2)
            observer=getattr(process,'_soundquill_observer',None)
            if observer and not observer.cancel_started and process.poll() is None:
                stop_owned(job,process,tree=True)
            unconfirmed=bool(observer and observer.cancel_started and not getattr(observer,'exit_verified',False))
            record_process(job['folder'], stage, 'exit_unconfirmed' if unconfirmed else 'exited', pid=process.pid,
                           exit_code=process.returncode, reason=exit_reason)
            with job['lock']:
                if unconfirmed:
                    retain_unconfirmed_asr(job,observer)
                elif observer:
                    # Keep ownership through raw parsing/normalization and the
                    # final publication lock; late cancellation is still read-
                    # verified and cannot become an unexamined cancelled state.
                    observer.observe()
                else:
                    job['process'] = None
                    job['process_stage'] = None
                    if observer:observer.close()
    return log_path

def process_job(job):
    started = time.perf_counter()
    gpu_acquired=False
    try:
        with job['lock']:
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
            with asr_gate_lock:
                if asr_blocked():raise RuntimeError(ASR_BLOCK_MESSAGE)
            job['state'] = 'running'
            save(job)
        config = runtime_config()
        source = job['folder']/('input'+job['extension'])
        media=read_json(job['folder']/'probing.log') if job.get('reuse_audio') else None
        if not isinstance(media,dict) or str(media.get('format',{}).get('size'))!=str(source.stat().st_size):
            try:
                probe = run_process(job,[binary('ffprobe'),'-v','error','-show_streams','-show_format','-of','json',str(source)],'probing',30)
            except RuntimeError:
                raise ValueError('文件损坏或格式无法解析。')
            media = json.loads(probe.read_text(encoding='utf-8'))
            job['probe_reused']=False
        else:
            job['probe_reused']=True
        if not any(s.get('codec_type')=='audio' for s in media.get('streams',[])):
            raise ValueError('该文件没有音轨，未调用ASR或生成导出。')
        job['stage']='checking_audio';save(job)
        audio,input_receipt,preparation,reuse=prepare_audio(job['folder'],source,media,
            lambda args,stage,timeout,**options:run_process(job,args,stage,timeout,**options),binary,
            reuse=job.get('reuse_audio',False))
        duration=preparation['duration_s']
        job['duration'] = duration
        job['audio_reused'] = reuse
        job['input_preparation']=preparation
        # Optional asset owns its process/state; no wait or shared ASR process slot.
        try:
            with job['lock']:
                if not job['cancel_event'].is_set():
                    audio_proxy_service.start(job['folder'],source,media,preparation,playback_media(job['folder'],job['extension']))
        except Exception:
            pass  # Optional asset setup must not prevent ASR or alter its identity.
        job['stage'] = 'waiting_gpu'
        save(job)
        with asr_gate_lock:
            if asr_blocked():raise RuntimeError(ASR_BLOCK_MESSAGE)
        while not gpu_lock.acquire(timeout=0.1):
            with asr_gate_lock:
                if asr_blocked():raise RuntimeError(ASR_BLOCK_MESSAGE)
            if job['cancel_event'].is_set():
                raise InterruptedError('已取消')
        gpu_acquired=True
        with asr_gate_lock:
            if asr_blocked():raise RuntimeError(ASR_BLOCK_MESSAGE)
        attempt_id=uuid.uuid4().hex
        job['asr_attempt_id']=attempt_id
        output=job['folder']/'asr-attempts'/attempt_id/'raw.json'
        output.parent.mkdir(parents=True,exist_ok=True)
        atomic_json(job['folder']/'asr_attempt.json',{'attempt_id':attempt_id})
        worker_config=worker_config_snapshot(config,output.parent)
        run_process(job,[config['asr_python'],'-B',str(ASR_WORKER),'--config',str(worker_config),
                         '--audio',str(audio),'--output',str(output),'--provider',job['provider'],
                         '--job-root',str(job['folder']),'--attempt-id',attempt_id,
                          '--input-receipt',str(input_receipt)]+worker_boundary_args(job),'transcribing',None)
        raw = json.loads(output.read_text(encoding='utf-8'))
        if raw.get('attempt_id')!=attempt_id:
            raise ValueError('转写结果不属于本次运行，未发布。')
        transcript = normalize(raw['chunks'],duration,raw['engine'])
        # Cancellation and export publication are serialized to avoid partial-success UI.
        with job['lock']:
            if job['cancel_event'].is_set():
                process=job.get('process')
                if getattr(process,'_soundquill_observer',None):
                    if stop_owned(job,process,tree=True):raise InterruptedError('已取消')
                    raise RuntimeError(asr_cancel_error(process))
                raise InterruptedError('已取消')
            if not finish_asr_owner(job,close=False):
                raise RuntimeError(job.get('asr_finish_error') or asr_cancel_error(job.get('process')))
            atomic_json(job['folder']/'raw.json',raw)
            files = {'txt':transcript['text']+'\n'}
            if transcript['segments']:
                files['srt'] = render_srt(transcript)
                files['vtt'] = render_vtt(transcript)
            files['json'] = json.dumps(transcript,ensure_ascii=False,indent=2)
            for ext, content in files.items():
                target = job['folder']/f'transcript.{ext}'
                temp = target.with_suffix('.tmp')
                temp.write_text(content,encoding='utf-8')
                temp.replace(target)
            job.update(state='completed',stage='completed',exports=list(files),transcript=transcript,
                       warnings=transcript['warnings'],elapsed_s=time.perf_counter()-started)
            process=job.get('process')
            if getattr(process,'asr_command_pipe',None) is not None:
                publish_asr_session(job,process)
            else:
                if not finish_asr_owner(job):
                    raise RuntimeError(job.get('asr_finish_error') or asr_cancel_error(process))
                save(job)
    except InterruptedError:
        with job['lock']:
            process=job.get('process');observer=getattr(process,'_soundquill_observer',None)
            if observer:
                if stop_owned(job,process,tree=True):
                    job.update(state='cancelled',stage='cancelled',error=None,exports=[],durable_chunks=durable_count(job['folder']))
                else:job.update(state='failed',stage='failed',error=asr_cancel_error(process),exports=[],durable_chunks=durable_count(job['folder']))
            else:job.update(state='cancelled',stage='cancelled',exports=[],durable_chunks=durable_count(job['folder']))
            save(job)
    except Exception as error:
        with job['lock']:
            process=job.get('process');observer=getattr(process,'_soundquill_observer',None)
            if observer and job['cancel_event'].is_set() and not observer.cancel_started:
                stop_owned(job,process,tree=True);error=RuntimeError(asr_cancel_error(process))
            if observer and not observer.cancel_started:
                if getattr(process,'asr_command_pipe',None) is not None:
                    if not stop_owned(job,process,tree=True,cancelled=False):
                        error=RuntimeError(asr_cancel_error(process))
                elif not finish_asr_owner(job):
                    error=RuntimeError(job.get('asr_finish_error') or asr_cancel_error(process))
            job.update(state='failed',stage='failed',error=str(error),exports=[],durable_chunks=durable_count(job['folder']))
            save(job)
    finally:
        try:
            process=job.get('process');observer=getattr(process,'_soundquill_observer',None)
            if observer and job.get('state')=='failed' and observer.cancel_started:
                recover_failed_asr_owner(job,observer)
        finally:
            if gpu_acquired:gpu_lock.release()

@app.get('/api/health')
def health():
    build=read_json(ROOT/'build-info.json') or {}
    build_commit=build.get('commit') if isinstance(build,dict) else None
    try:
        config,engine_state = runtime_config_state()
        providers = available_engines(config)
        return {'service_ready':True,'ready':True,'version':app.version,'build_commit':build_commit,'providers':providers,'default_provider':next(iter(providers),None),
                'desktop_instance':os.environ.get('SOUNDQUILL_DESKTOP_INSTANCE'),**engine_state}
    except Exception as error:
        message=str(error) if isinstance(error,RuntimeSetupError) else '本地转写配置检测失败，请检查已有引擎配置。'
        return {'service_ready':True,'ready':False,'providers':[],'version':app.version,'build_commit':build_commit,'error':message,
                'desktop_instance':os.environ.get('SOUNDQUILL_DESKTOP_INSTANCE')}

def require_asr(provider):
    readiness=health()
    if not readiness['ready']:
        raise HTTPException(503,'本地转写未就绪；未创建或继续 ASR 任务。字幕/文本导入与在线分析仍可使用。')
    selected = provider if provider is not None else readiness.get('default_provider')
    if selected not in readiness['providers']:
        raise HTTPException(503,'所选本地转写引擎未配置；未创建或继续 ASR 任务。')
    return selected

@app.get('/api/jobs')
def history():
    with db() as con:
        rows = con.execute("""
            SELECT COALESCE(summary, (SELECT metadata FROM jobs WHERE id=job_views.id))
            FROM job_views ORDER BY job_rowid DESC LIMIT 50
        """)
        entries = []
        for (metadata,) in rows:
            entry = json.loads(metadata)
            entry.pop('transcript', None)  # Compatibility with legacy nonstandard JSON.
            entries.append(entry)
    return JSONResponse(entries)

def file_record_busy(public):
    """Do not remove a row while any owner or unresolved ASR gate needs it."""
    identifier=public['id']
    if public.get('asr_exit_guard_pending') or public.get('asr_exit_unconfirmed') or identifier in unconfirmed_asr or asr_blocked():
        return '转写退出安全状态尚未确认，暂不能移除记录或回收原文件。'
    if public.get('state') not in ('completed','failed','cancelled'):
        return '任务仍在运行，请完成或停止任务后再移除记录。'
    owner=jobs.get(identifier,{})
    summary=summary_runs.get(identifier,{})
    for run in (owner,summary):
        thread=run.get('thread')
        if run.get('process') is not None or thread is not None and thread.is_alive():
            return '任务工作器尚未退出，暂不能移除记录或回收原文件。'
    if public.get('summary_status') in ('queued','running','cancelling') or summary.get('state') in ('queued','running','cancelling'):
        return '摘要仍在运行，请完成或停止后再移除记录。'
    if any(run.get('document',{}).get('project_id')==identifier for run in analysis_service.runs.values()):
        return '项目分析仍在运行，请完成或停止后再移除记录。'
    if reader_service.owners.get(identifier,0)>0:
        return '分层阅读连接尚未结束，请等待请求退出后再移除记录。'
    if identifier in workflow_service.watchers or any(key[0]==identifier for key in workflow_service.runs):
        return '自动分析仍在运行，请完成或停止后再移除记录。'
    workflow=workflow_service.load(identifier)
    if workflow and workflow.get('state')=='armed':
        return '自动分析仍已开启，请完成或停止后再移除记录。'
    folder=project_folder(public).resolve()
    if any(Path(run.get('folder','')).resolve()==folder for run in audio_proxy_service.live):
        return '音轨处理工作器尚未退出，请稍后再移除记录。'
    proxy=audio_proxy_service.tasks.get(str(folder))
    if proxy and (proxy.get('process') is not None or proxy.get('thread') is not None and proxy['thread'].is_alive() or
                  proxy.get('public',{}).get('state') in ('queued','encoding','validating','cancelling')):
        return '音轨仍在处理，请完成或停止后再移除记录。'
    return None

@app.get('/api/jobs/{identifier}/source-file')
def original_file_info(identifier:str):
    with workflow_service.lock,analysis_service.lock,jobs_registry_lock,summary_registry_lock,asr_gate_lock,audio_proxy_service.lock:
        public=lookup(identifier)
        result=source_file_info(public)
        busy=file_record_busy(public)
        if busy:
            result['can_trash']=False
            result['message']=result['message']+' '+busy
        return result

@app.delete('/api/jobs/{identifier}')
def delete_file_record(identifier:str):
    # Match workflow -> analysis -> registry ordering used by arm/resume.
    # Summary registration rechecks the row while holding its own registry lock.
    # A tombstone also rejects a concurrent reader's already-captured stale save.
    with workflow_service.lock,analysis_service.lock,jobs_registry_lock,summary_registry_lock,asr_gate_lock,audio_proxy_service.lock:
        public=lookup(identifier)
        busy=file_record_busy(public)
        if busy:raise HTTPException(409,busy)
        with db() as con:
            con.execute('INSERT OR IGNORE INTO deleted_file_records VALUES (?)',(identifier,))
            if public.get('asr_verified_attempts'):
                proof_lookup = {key: public[key] for key in ('id', 'storage_root', 'asr_verified_attempts') if key in public}
                con.execute('INSERT INTO deleted_asr_proofs VALUES (?,?)', (identifier, json.dumps(proof_lookup)))
            con.execute('DELETE FROM jobs WHERE id=?',(identifier,))
        jobs.pop(identifier,None)
        summary_runs.pop(identifier,None)
        return {'status':'deleted','id':identifier,'original_file_unchanged':True,'project_files_retained':True}

def enqueue_media_job(identifier,folder,name,extension,provider,policy,provenance):
    job = dict(id=identifier,name=name,extension=extension,provider=provider,state='queued',stage='queued',
               exports=[],error=None,warnings=[],folder=folder,storage_root=str(folder.parent),cancel_event=threading.Event(),lock=threading.Lock(),process=None,
               source_file=provenance)
    if policy!='fixed20':job['input_boundary_policy']=policy
    with jobs_registry_lock, asr_gate_lock:
        jobs[identifier] = job
        save(job)
    job['thread'] = threading.Thread(target=process_job,args=(job,),daemon=True)
    job['thread'].start()
    return save(job)

@app.post('/api/jobs/import-media')
def import_native_media(payload:dict):
    if payload.get('subtitle') is not None:
        return import_media_subtitle(payload)
    with asr_gate_lock:
        if asr_blocked():raise HTTPException(409,ASR_BLOCK_MESSAGE)
    provider=payload.get('provider')
    if provider is not None and provider not in ('nano','sensevoice'):raise HTTPException(400,'未知ASR引擎。')
    try:
        path,provenance=native_source(payload.get('path'),ALLOWED)
    except OverflowError as error:raise HTTPException(413,str(error)) from None
    except ValueError as error:raise HTTPException(400,str(error)) from None
    except OSError as error:raise HTTPException(400,f'无法读取所选原文件：{error}') from None
    provider=require_asr(provider)
    try:policy=boundary_policy(provider,payload.get('input_boundary_policy','fixed20'))
    except ValueError as error:raise HTTPException(400,str(error)) from None
    identifier=uuid.uuid4().hex
    folder=new_storage_root()/identifier
    folder.mkdir()
    source=folder/('input'+path.suffix.lower())
    try:
        copy_native_source(path,source,provenance)
    except (OSError,ValueError,OverflowError) as error:
        source.unlink(missing_ok=True)
        folder.rmdir()
        if isinstance(error,OverflowError):raise HTTPException(413,str(error)) from None
        raise HTTPException(400,str(error) if isinstance(error,ValueError) else f'原文件未能导入：{error}') from None
    return enqueue_media_job(identifier,folder,path.name,path.suffix.lower(),provider,policy,provenance)


@app.post('/api/media/subtitle-preview')
def preview_media_subtitles(payload:dict):
    from .subtitle_source import discover,public_preview
    try:
        path,_=native_source(payload.get('path'),ALLOWED)
        return public_preview(discover(path,binary))
    except (ValueError,OSError,RuntimeError,OverflowError) as error:
        raise HTTPException(400,str(error)) from None


def import_media_subtitle(payload):
    from .subtitle_source import discover
    choice=payload.get('subtitle')
    if not isinstance(choice,dict) or not (choice.get('confirmed') is True or choice.get('selection')=='use-subtitle'):
        raise HTTPException(400,'请选择要使用的字幕来源。')
    try:
        path,provenance=native_source(payload.get('path'),ALLOWED)
        detected=discover(path,binary)
        candidate=next((item for item in detected['candidates'] if item['id']==choice.get('id')),None)
        if not candidate or not candidate['usable'] or candidate['sha256']!=choice.get('sha256') or detected['media_identity']!=choice.get('media_identity'):
            raise ValueError('字幕或媒体已变化，请重新检测并确认。')
        if candidate['warnings'] and choice.get('accept_warnings') is not True:
            raise ValueError('字幕范围或时间存在问题，请明确选择仍使用或改用本地识别。')
    except (ValueError,OSError,RuntimeError,OverflowError) as error:
        raise HTTPException(400,str(error)) from None
    identifier=uuid.uuid4().hex;folder=new_storage_root()/identifier;folder.mkdir()
    transcript=candidate['transcript']
    try:
        copy_native_source(path,folder/('input'+path.suffix.lower()),provenance)
        (folder/'source.original').write_text(candidate['text'],encoding='utf-8')
        files={'txt':transcript['text'],'json':json.dumps(transcript,ensure_ascii=False),'srt':render_srt(transcript),'vtt':render_vtt(transcript)}
        for extension,content in files.items():(folder/f'transcript.{extension}').write_text(content,encoding='utf-8')
        return save(dict(id=identifier,name=path.name,extension=path.suffix.lower(),state='completed',stage='completed',provider='imported-source',
            exports=list(files),transcript=transcript,duration=detected['duration'],storage_root=str(folder.parent),source_file=provenance,
            warnings=candidate['warnings'],error=None,input_source={'kind':'media-subtitle','format':candidate['format'],
            'label':candidate['label'],'language':candidate['language'],'sha256':candidate['sha256'],'span':candidate['span'],
            'segment_count':len(transcript['segments']),'checks':'structure-and-timeline','selected_by_user':True,'content_confirmed_by_user':choice.get('confirmed') is True}))
    except (OSError,ValueError,OverflowError) as error:
        # A unique, newly-created unpublished folder belongs only to this import.
        shutil.rmtree(folder)
        raise HTTPException(400,'字幕导入未完成，未创建任务：'+str(error)) from None

@app.post('/api/jobs')
async def create_job(file: UploadFile=File(...), provider: str | None=None,input_boundary_policy: str='fixed20'):
    with asr_gate_lock:
        if asr_blocked():raise HTTPException(409,ASR_BLOCK_MESSAGE)
    extension = Path(file.filename or '').suffix.lower()
    if extension not in ALLOWED:
        raise HTTPException(400,'支持 MP4、MKV、MOV、MP3、WAV，请选择有效音视频文件。')
    if provider is not None and provider not in ('nano','sensevoice'):
        raise HTTPException(400,'未知ASR引擎。')
    provider=require_asr(provider)
    try:policy=boundary_policy(provider,input_boundary_policy)
    except ValueError as error:raise HTTPException(400,str(error)) from None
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
    return enqueue_media_job(identifier,folder,Path(file.filename).name,extension,provider,policy,{'kind':'browser-upload','original_path':None})

@app.post('/api/settings/trial-engine')
def setup_trial_engine(payload:dict):
    from .trial_engine import save_first_engine
    try:return save_first_engine(runtime_config_path(),payload)
    except (ValueError,OSError) as error:
        if isinstance(error,OSError):raise HTTPException(400,'本试用版引擎路径未能保存；未执行识别。') from None
        raise HTTPException(400,str(error)) from None

@app.post('/api/jobs/import-transcript')
def import_transcript(payload:dict):
    from .text_import import parse_source
    from .import_detection import prepare_transcript_import,ImportDetectionError
    from .transcript import render_srt,render_vtt
    try:prepared=prepare_transcript_import(payload,parse_source=parse_source)
    except ImportDetectionError as error:raise HTTPException(413 if error.code=='text_too_large' else 400,str(error)) from None
    except OverflowError as error:raise HTTPException(413,str(error)) from None
    except ValueError as error:raise HTTPException(400,str(error)) from None
    transcript=prepared['transcript'];kind=prepared['original_format'];extension=prepared['storage_extension']
    name=payload.get('name')
    name=Path(name).name if isinstance(name,str) and name.strip() else ('粘贴文本' if kind=='plain' else '粘贴字幕')+extension
    identifier=uuid.uuid4().hex;folder=new_storage_root()/identifier;folder.mkdir()
    (folder/'source.original').write_bytes(prepared['original_text'].encode('utf-8'))
    (folder/'transcript.txt').write_text(transcript['text'],encoding='utf-8')
    (folder/'transcript.json').write_text(json.dumps(transcript,ensure_ascii=False),encoding='utf-8')
    exports=['txt','json']
    if prepared['export_timestamps']:
        (folder/'transcript.srt').write_text(render_srt(transcript),encoding='utf-8')
        (folder/'transcript.vtt').write_text(render_vtt(transcript),encoding='utf-8');exports+=['srt','vtt']
    # A completed text-source record only; no media job, worker, GPU lock or ASR gate mutation.
    return save(dict(id=identifier,name=name,extension=extension,state='completed',stage='completed',provider='imported-source',
        exports=exports,transcript=transcript,duration=transcript['duration'],storage_root=str(folder.parent),warnings=transcript.get('warnings',[]),error=None,
        input_source={'kind':'text','format':kind,'sha256':transcript['original_input_sha256'],'segment_count':len(transcript['segments'])}))

LIVE_ASR_STAGES=frozenset(('worker_entry','fingerprinting','fingerprint_ready','imports','imports_complete',
    'cuda_ready','model_loading','model_loaded','chunk_inference','chunk_completed','serializing','completed'))

def lookup(identifier, *, compact=False):
    with asr_gate_lock:
        public=project_reads.lookup(identifier, compact=compact)
        job=jobs.get(identifier)
    if job:
        if public.get('state')=='running' and public.get('stage')=='transcribing' and public.get('asr_attempt_id'):
            stage=read_json(job['folder']/'asr_stage.json')
            if (isinstance(stage,dict) and stage.get('attempt_id')==public['asr_attempt_id'] and
                    isinstance(stage.get('stage'),str) and stage['stage'] in LIVE_ASR_STAGES):
                public['asr_stage']=stage['stage']
        progress = job['folder']/'asr_progress.json'
        if progress.exists():
            try:
                value=json.loads(progress.read_text(encoding='utf-8'))
                if job.get('asr_attempt_id') and value.get('attempt_id')==job['asr_attempt_id']:
                    public['progress']=value
                elif job['state']=='completed' and not job.get('asr_attempt_id'):
                    public['progress']=value  # Read-only compatibility for r6 history.
            except (OSError,ValueError): pass
    return public

def get_job(identifier: str, *, compact=False):
    public=lookup(identifier, compact=compact)
    recovery=asr_recovery_view(public)
    if recovery:public['asr_recovery']=recovery
    proxy=audio_proxy_service.snapshot(project_folder(public))
    if proxy:public['audio_proxy']=proxy
    return public

@app.get('/api/jobs/{identifier}')
def job_status(identifier: str):
    return JSONResponse(get_job(identifier, compact=True))

@app.post('/api/jobs/{identifier}/asr-recovery/clear')
def clear_asr_recovery(identifier: str):
    with jobs_registry_lock, asr_gate_lock:
        public = lookup(identifier)
        with db() as con:
            rows = {job_id: json.loads(metadata) for job_id, metadata in con.execute('SELECT id, metadata FROM jobs')}
        if (any(job['state'] in ASR_ACTIVE_STATES for job in jobs.values()) or
                any(row['state'] in ASR_ACTIVE_STATES for row in rows.values())):
            raise HTTPException(409, ASR_CLEAR_BUSY)
        recovery = asr_recovery_view(public)
        if recovery is None:
            raise HTTPException(409, '此任务没有可手动解除的转写安全锁。')
        retained = {}
        for owner in unconfirmed_asr.values():
            if isinstance(owner, ObservedASR):
                retained[id(owner.process)] = (owner.process, owner)
            elif owner is not None:
                retained[id(owner)] = (owner, None)
        for job in jobs.values():
            process = job.get('process')
            if process is not None and (job.get('process_stage') == 'transcribing' or
                                        getattr(process, '_soundquill_observer', None) is not None):
                retained.setdefault(id(process), (process, None))
        if any(asr_process_may_be_alive(process, observer) for process, observer in retained.values()):
            raise HTTPException(409, ASR_CLEAR_BUSY)
        try:
            if not asr_sessions.clear_exited_retirement():
                raise HTTPException(409, ASR_CLEAR_BUSY)
            if recovery['can_start_new_task']:
                return get_job(identifier)
            for process, observer in retained.values():
                close_exited_asr_handles(process, observer)
        except OSError as error:
            raise HTTPException(409, '暂未能安全关闭旧转写进程句柄，请稍后重新确认。') from error

        cleared_at = datetime.now(timezone.utc).isoformat()
        fields = dict(asr_exit_guard_pending=False, asr_exit_unconfirmed=False,
                      asr_recovery_cleared_at=cleared_at)
        affected = {identifier, *unconfirmed_asr}
        affected.update(job_id for job_id, row in rows.items()
                        if row.get('asr_exit_guard_pending') or row.get('asr_exit_unconfirmed'))
        attempt_jobs = {row['asr_attempt_id']: job_id for job_id, row in rows.items()
                        if isinstance(row.get('asr_attempt_id'), str)}
        markers = {}
        for path in asr_gate_markers():
            marker = read_json(path)
            attempt = marker.get('attempt_id') if isinstance(marker, dict) else None
            if not isinstance(attempt, str) or not re.fullmatch('[0-9a-f]{32}', attempt):
                continue
            if (path.name == 'asr-exit-unconfirmed.json' and 'status' not in marker and 'job_id' not in marker
                    and marker.get('reason') == 'process_scope_unconfirmed' and attempt in attempt_jobs):
                marker = {**marker, 'status': 'pending', 'job_id': attempt_jobs[attempt]}
            if isinstance(marker.get('job_id'), str) and marker.get('status') in ('pending', 'verified', 'user_cleared'):
                resolved = resolved_gate(marker)
                markers[path] = (marker, resolved)
                if not resolved:
                    affected.add(marker['job_id'])
        audits = {}
        for path, (marker, resolved) in markers.items():
            job_id = marker['job_id']
            if not resolved or (job_id in affected and rows.get(job_id, {}).get('asr_attempt_id') == marker['attempt_id']):
                audits[path] = marker
        updated = affected.intersection(rows)
        for job_id in updated:
            attempt = rows[job_id].get('asr_attempt_id')
            if isinstance(attempt, str) and re.fullmatch('[0-9a-f]{32}', attempt):
                path = DATA / 'asr-gates' / (attempt + '.json')
                if not path.exists():
                    audits[path] = {'job_id': job_id, 'attempt_id': attempt}

        try:
            with db() as con:
                for job_id in updated:
                    con.execute('UPDATE jobs SET metadata=json_patch(metadata,?) WHERE id=?', (json.dumps(fields), job_id))
                # Keep the DB guards and in-memory gate until the audits are written.
                for path, marker in audits.items():
                    if marker.get('status') == 'verified':
                        marker = {**marker, 'previous_status': 'verified', 'previous_reason': marker.get('reason')}
                    atomic_json(path, {**marker, 'status': 'user_cleared', 'cleared_at': cleared_at, 'reason': ASR_CLEAR_REASON})
        except OSError as error:
            raise HTTPException(503, '未能保存安全锁审计记录，请稍后重试。') from error

        unconfirmed_asr.clear()
        for job_id, job in jobs.items():
            if job_id in updated:
                job.update(fields)
            if id(job.get('process')) in retained:
                job.update(process=None, process_stage=None)
        return get_job(identifier)

@app.post('/api/jobs/{identifier}/cancel')
def cancel(identifier: str):
    job = jobs.get(identifier)
    if not job:
        raise HTTPException(409,'此任务不在当前会话运行。')
    with job['lock']:
        audio_proxy_service.cancel(job['folder'])
        if job['state'] in ('completed','failed','cancelled'):
            return get_job(identifier)
        job['cancel_event'].set()
        cancel_attempt(job['folder'],job.get('asr_attempt_id'))
        job.update(state='cancelling',stage='cancelling',exports=[])
        save(job)
    return lookup(identifier)

@app.get('/api/jobs/{identifier}/resume-info')
def resume_info(identifier: str):
    public=lookup(identifier)
    folder=Path(public.get('storage_root',str(DATA)))/identifier
    durable=durable_count(folder)
    old_progress=read_json(folder/'asr_progress.json') or {}
    legacy=old_progress.get('completed_chunks',0) if not old_progress.get('attempt_id') else 0
    return {
        'available':not asr_blocked() and public['state'] in ('failed','cancelled') and (folder/('input'+public['extension'])).is_file(),
        'audio_available':(folder/'audio.wav').is_file() or bool(read_json(folder/'audio_current.json')),'durable_chunks':durable,
        'legacy_unrecoverable_chunks':max(0,legacy-durable),
        'mode':'checkpoint' if durable else 'audio-only',
        'message':ASR_BLOCK_MESSAGE if asr_blocked() else '仅补未完成段；开始前校验音轨与模型配置。' if durable else
                  '旧版本段结果未落盘，无法恢复；可复用已有音轨重新识别。'}

@app.post('/api/jobs/{identifier}/resume')
def resume_job(identifier: str):
    with jobs_registry_lock:
        with asr_gate_lock:
            if asr_blocked():raise HTTPException(409,ASR_BLOCK_MESSAGE)
        public=lookup(identifier)
        if public['state'] not in ('failed','cancelled'):
            raise HTTPException(409,'仅停止或失败的任务可以继续；已有运行不会重复提交。')
        require_asr(public.get('provider','nano'))
        folder=Path(public.get('storage_root',str(DATA)))/identifier
        if not (folder/('input'+public['extension'])).is_file():
            raise HTTPException(409,'原媒体不在已有任务目录中，未创建重跑。')
        # Preserve old state and diagnostic files before replacing current markers.
        history=list(public.get('attempt_history',[]))
        history.append({k:public.get(k) for k in ('state','stage','error','elapsed_s','asr_attempt_id')})
        archive=folder/'asr-attempts'/('before-resume-'+uuid.uuid4().hex)
        archive.mkdir(parents=True,exist_ok=True)
        for name in ('asr_entry.json','asr_stage.json','asr_progress.json','process-events.jsonl',
                     'probing.log','extracting.log','transcribing.log'):
            path=folder/name
            if path.is_file():shutil.copy2(path,archive/name)
        info=resume_info(identifier)
        job={**public,'folder':folder,'state':'queued','stage':'queued','error':None,'exports':[],
             'attempt_history':history,'reuse_audio':True,'resume_mode':info['mode'],
             'asr_attempt_id':None,
             'legacy_unrecoverable_chunks':info['legacy_unrecoverable_chunks'],
             'cancel_event':threading.Event(),'lock':threading.Lock(),'process':None}
        job.pop('progress',None)
        job.pop('asr_recovery_cleared_at',None)
        jobs[identifier]=job;save(job)
        job['thread']=threading.Thread(target=process_job,args=(job,),daemon=True);job['thread'].start()
        return save(job)

@app.get('/api/jobs/{identifier}/export/{extension}')
def export(identifier: str, extension: str, layout: str = 'original'):
    job = lookup(identifier)
    if job['state'] != 'completed' or extension not in job['exports']:
        raise HTTPException(409,'任务未成功完成，或此格式没有可靠数据。')
    if extension not in ('txt','json','srt','vtt'):
        raise HTTPException(400,'未知导出格式。')
    if layout not in ('original','reading') or layout == 'reading' and extension not in ('srt','vtt'):
        raise HTTPException(400,'此格式不支持所选字幕布局。')
    if layout == 'reading':
        value = subtitle_layout(job['transcript'])
        if value['status'] != 'ready':
            raise HTTPException(409, {'code': value['status'], 'message': value['warnings'][0]})
        content = render_subtitle_srt(value) if extension == 'srt' else render_subtitle_vtt(value)
        suffix = '-近似时间' if value['approximate'] else ''
        name = f'SoundQuill-{identifier[:8]}-按句字幕{suffix}.{extension}'
        fallback = f'SoundQuill-{identifier[:8]}-reading' + ('-approximate' if value['approximate'] else '') + f'.{extension}'
        return Response(content, media_type='application/x-subrip' if extension == 'srt' else 'text/vtt',
                        headers={'Content-Disposition': f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(name)}'})
    return FileResponse(project_folder(job)/f'transcript.{extension}',filename=f'SoundQuill-{identifier[:8]}.{extension}')

@app.get('/api/jobs/{identifier}/subtitles')
def reading_subtitles(identifier: str):
    job = lookup(identifier)
    if job['state'] != 'completed':
        raise HTTPException(409,'转写完成后才提供按句字幕。')
    return JSONResponse(subtitle_layout(job.get('transcript') or {}))

@app.get('/api/jobs/{identifier}/media')
def job_media(identifier: str):
    job = lookup(identifier)
    try:path=playback_media(project_folder(job),job['extension'])
    except AudioIntegrityError as error:raise HTTPException(409,str(error)) from None
    return FileResponse(path)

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
            worker_config=worker_config_snapshot(config,run['folder'])
            run_process(run,command+['--config',str(worker_config),'--transcript',str(run['folder']/'transcript.json'),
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
        job=lookup(identifier)  # Deletion may have won after the earlier read.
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
        else:directory=DATA  # R11 candidate never defaults into an older shared media directory.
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
analysis_service.source_identity=project_reads.identity
from .analysis_workflow import install_workflow
workflow_service=install_workflow(app,lambda:DATA,lookup,project_folder,analysis_service)
from .reader_service import install_reader
def reader_media_available(identifier):
    job=lookup(identifier)
    if (job.get('input_source') or {}).get('kind')=='text':
        return False
    try:
        return playback_media(project_folder(job),job.get('extension','')).is_file()
    except AudioIntegrityError:
        return False

reader_service=install_reader(app,analysis_service,reader_media_available)
model_downloads=install_model_routes(app,manifest_path=MODEL_MANIFEST,runtime_path=runtime_config_path,
                                     models_root=MODELS_ROOT,config_hints=model_config_hints())

if (ROOT/'dist').is_dir():
    app.mount('/',StaticFiles(directory=ROOT/'dist',html=True),name='frontend')
