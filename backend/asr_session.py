"""Owner of the single idle ASR process and its private command pipe."""
import json
import math
import os
import threading
from pathlib import Path

from .asr_checkpoint import atomic_json, read_json
from .asr_process_observer import asr_process_may_be_alive, close_exited_asr_handles


def runtime_key(config, provider):
    def identity(path):
        stat = path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

    model = Path(config[f'{provider}_model'])
    files = sorted(path for path in model.rglob('*') if path.is_file())
    if provider == 'nano':
        code = Path(config['nano_code'])
        files.extend(code / path for path in ('model.py', 'tools/utils.py', 'ctc.py'))
    files.append(Path(config['asr_python']))
    return provider, tuple(sorted(config.items())), tuple((str(path), identity(path)) for path in files)


def send_command(process, args):
    # The parent serializes commands and sends one only after durable ownership.
    stream = process.asr_command_pipe
    stream.write(json.dumps(args, ensure_ascii=True).encode('ascii') + b'\n')
    stream.flush()


def publish_session_progress(output, job_root, attempt, previous):
    primary = read_json(output.with_name('worker-progress.json'))
    if not primary or primary.get('attempt_id') != attempt:
        return previous
    primary.pop('primary_growth_allowance_mib', None)
    if primary.pop('secondary_active', False):
        secondary = read_json(output.parent/'secondary'/'worker-progress.json')
        if (secondary and secondary.get('attempt_id') == attempt and
                secondary.get('checkpoint_signature') == primary['checkpoint_signature']):
            primary['completed_chunks'] += secondary['completed_chunks']
    if primary != previous:
        atomic_json(job_root/'asr_progress.json', primary)
    return primary


def session_watch_stage(output, job_root, attempt):
    primary = read_json(job_root/'asr_stage.json')
    if primary and primary.get('stage') == 'waiting_secondary' and primary.get('attempt_id') == attempt:
        secondary = read_json(output.parent/'secondary'/'asr_stage.json')
        if secondary and secondary.get('attempt_id') == attempt:
            return secondary
    return primary


def retire_session(process):
    process.asr_command_pipe.close()
    observer = process._soundquill_observer
    evidence = observer.wait_observed(2)
    if not evidence['tree_complete']:
        process.scope.terminate_owned_group()
        evidence = observer.wait_observed(2)
    observer.event('session_retired', **evidence)
    if not evidence['tree_complete']:
        raise RuntimeError('常驻转写进程退出未确认，未启动新转写。')
    observer.close()
    process.close_owned()


class ASRSessionPool:
    def __init__(self):
        self._lock = threading.RLock()
        self._idle = None
        self._timer = None
        self._closed = False
        self.retirement_failed = False

    def checkout(self, key):
        with self._lock:
            if self._closed or self.retirement_failed:
                raise RuntimeError('常驻转写进程正在关闭或退出仍待确认。')
            process = self._idle
            if process is None:
                return None
            self._timer.cancel()
            if process.asr_runtime_key == key and process.poll() is None:
                self._idle = None
                return process
            self._retire(process)
            return None

    def _retire(self, process):
        with self._lock:
            if self._idle is not process:
                return
            try:
                retire_session(process)
            except (OSError, RuntimeError):
                self.retirement_failed = True
                raise
            self._idle = None
            self.retirement_failed = False

    def _expire(self, process, timer):
        with self._lock:
            if self._timer is not timer:
                return
            try:
                self._retire(process)
            except (OSError, RuntimeError):
                # Keep ownership and the gate available to shutdown.
                process._soundquill_observer.event('session_idle_exit_unconfirmed')

    def park(self, process):
        try:
            seconds = float(os.environ.get('SOUNDQUILL_ASR_IDLE_TIMEOUT_S', '300'))
        except ValueError:
            seconds = 300
        if not math.isfinite(seconds) or seconds <= 0:
            seconds = 300
        with self._lock:
            self._idle = process
            if self._closed:
                self._retire(process)
                return
            timer = threading.Timer(seconds, lambda: self._expire(process, timer))
            timer.daemon = True
            self._timer = timer
            timer.start()

    def shutdown(self):
        with self._lock:
            self._closed = True
            if self._timer:
                self._timer.cancel()
            if self._idle is not None:
                self._retire(self._idle)

    def clear_exited_retirement(self):
        with self._lock:
            if self._idle is not None:
                if asr_process_may_be_alive(self._idle):
                    return False
                close_exited_asr_handles(self._idle)
                self._idle.asr_command_pipe.close()
                if self._timer:
                    self._timer.cancel()
                self._timer = None
                self._idle = None
            self.retirement_failed = False
            return True

    def reopen(self):
        with self._lock:
            self._closed = False
