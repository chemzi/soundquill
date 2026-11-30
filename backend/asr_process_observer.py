"""Read-only identity and exit evidence for observed ASR processes.

Snapshots alone cannot establish complete historical descendant coverage.
An execution-before-assignment boundary is never accepted. Native owners may
add an anonymous job assigned before any user code runs, with no breakaway.
"""
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes as W
from pathlib import Path
from .windows_asr_job import scope_limits_valid

class ProcessEntry(ctypes.Structure):
    _fields_ = [('size', W.DWORD), ('usage', W.DWORD), ('pid', W.DWORD),
                ('heap', ctypes.c_size_t), ('module', W.DWORD), ('threads', W.DWORD),
                ('parent', W.DWORD), ('priority', W.LONG), ('flags', W.DWORD), ('exe', W.WCHAR * 260)]

class WindowsQuery:
    """No termination access rights or termination APIs exist at this boundary."""
    def __init__(self):
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        signatures = {
            'OpenProcess': ([W.DWORD, W.BOOL, W.DWORD], W.HANDLE),
            'WaitForSingleObject': ([W.HANDLE, W.DWORD], W.DWORD),
            'GetProcessId': ([W.HANDLE], W.DWORD),
            'GetProcessTimes': ([W.HANDLE] + [ctypes.POINTER(W.FILETIME)] * 4, W.BOOL),
            'GetExitCodeProcess': ([W.HANDLE, ctypes.POINTER(W.DWORD)], W.BOOL),
            'CreateToolhelp32Snapshot': ([W.DWORD, W.DWORD], W.HANDLE),
            'Process32FirstW': ([W.HANDLE, ctypes.POINTER(ProcessEntry)], W.BOOL),
            'Process32NextW': ([W.HANDLE, ctypes.POINTER(ProcessEntry)], W.BOOL),
            'CloseHandle': ([W.HANDLE], W.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            method = getattr(self.api, name); method.argtypes = arguments; method.restype = result

    def snapshot(self):
        handle = self.api.CreateToolhelp32Snapshot(2, 0)
        if handle == ctypes.c_void_p(-1).value:
            raise OSError(ctypes.get_last_error(), 'snapshot_failed')
        try:
            entry = ProcessEntry(); entry.size = ctypes.sizeof(entry); parents = {}
            if not self.api.Process32FirstW(handle, ctypes.byref(entry)):
                raise OSError(ctypes.get_last_error(), 'snapshot_failed')
            while True:
                parents[entry.pid] = entry.parent
                if not self.api.Process32NextW(handle, ctypes.byref(entry)):
                    if ctypes.get_last_error() != 18:
                        raise OSError(ctypes.get_last_error(), 'snapshot_failed')
                    break
            return parents
        finally:
            self.api.CloseHandle(handle)

    def open(self, pid):
        handle = self.api.OpenProcess(0x100000 | 0x1000, False, pid)
        if not handle:
            raise OSError(ctypes.get_last_error(), 'query_denied')
        return handle

    def state(self, handle):
        times = [W.FILETIME() for _ in range(4)]; code = W.DWORD()
        if not self.api.GetProcessTimes(handle, *[ctypes.byref(item) for item in times]):
            raise OSError(ctypes.get_last_error(), 'query_failed')
        if not self.api.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise OSError(ctypes.get_last_error(), 'query_failed')
        wait = self.api.WaitForSingleObject(handle, 0)
        if wait not in (0, 258):
            raise OSError(ctypes.get_last_error(), 'wait_failed')
        stamp = lambda value: (value.dwHighDateTime << 32) | value.dwLowDateTime
        return {'pid': self.api.GetProcessId(handle), 'creation_filetime': stamp(times[0]),
                'exit_filetime': stamp(times[1]), 'wait_result': wait, 'exit_code': code.value}

    def close(self, handle):
        self.api.CloseHandle(handle)

class ObservedASR:
    def __init__(self, process, folder, attempt_id, query=None):
        self.process, self.folder, self.attempt_id = process, Path(folder), attempt_id
        self.lock = threading.RLock(); self.started = time.monotonic()
        self.objects = {}; self.worker_pid = None; self.issues = set(); self.closed = False
        self.cancel_started = False; self.tool_attempted = False
        self.create_event_directory = True
        self.query = query
        try:
            self.query = query or WindowsQuery()
            state = self.query.state(int(process._handle))
            if state['pid'] != process.pid or not state['creation_filetime']:
                raise ValueError('identity_mismatch')
            self.objects[process.pid] = {'handle': int(process._handle), 'owned_handle': False,
                                        'creation': state['creation_filetime'], 'role': 'launcher'}
            if getattr(process,'scope',None):process.scope.root_creation=state['creation_filetime']
        except (OSError, ValueError, AttributeError, TypeError):
            self.issues.add('launcher_identity_unknown')

    def event(self, kind, **fields):
        # Callers supply only allowlisted numeric state and fixed labels, never
        # argv, paths, exception text, environment, media or transcript content.
        row = {'elapsed_ms': round((time.monotonic() - self.started) * 1000, 3),
               'event': kind, 'attempt_id': self.attempt_id, **fields}
        try:
            path = self.folder / 'asr-attempts' / self.attempt_id / 'cancel-process-events.jsonl'
            if self.create_event_directory:
                path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as target:
                target.write(json.dumps(row, ensure_ascii=False) + '\n'); target.flush(); os.fsync(target.fileno())
        except OSError:
            pass

    def observe(self):
        with self.lock:
            if self.closed:
                return
            if self.query is None:
                self.issues.add('query_unavailable'); return
            try:
                parents = self.query.snapshot()
            except OSError:
                self.issues.add('snapshot_failed'); return
            try:
                entry = json.loads((self.folder / 'asr_entry.json').read_text(encoding='utf-8'))
                if entry.get('attempt_id') == self.attempt_id:
                    pid = entry.get('pid')
                    if type(pid) is not int or pid <= 0:
                        self.issues.add('worker_identity_mismatch')
                    elif self.worker_pid is not None and self.worker_pid != pid:
                        self.issues.add('worker_identity_changed')
                    elif pid in self.objects:
                        if self.objects[pid]['role'] in ('launcher', 'descendant'):
                            self.objects[pid]['role'] = 'worker'; self.worker_pid = pid
                    elif pid in parents and parents[pid] == self.process.pid:
                        if self._capture(pid, self.process.pid, 'worker'):
                            self.worker_pid = pid
                    else:
                        self.issues.add('worker_identity_unknown')
            except FileNotFoundError:
                pass  # Handshake not written yet; missing worker stays unknown.
            except (OSError, ValueError, AttributeError):
                self.issues.add('worker_entry_unreadable')
            # Each new edge is checked against a retained parent's creation
            # identity, including PID reuse. Never terminate a discovered PID.
            for _ in range(128):
                added = False
                for pid, parent in parents.items():
                    if pid not in self.objects and parent in self.objects:
                        if len(self.objects) >= 128:
                            self.issues.add('observation_limit'); return
                        added |= self._capture(pid, parent, 'descendant')
                if not added:
                    break

    def _capture(self, pid, parent, role):
        handle = None
        try:
            parent_state = self.query.state(self.objects[parent]['handle'])
            if parent_state['creation_filetime'] != self.objects[parent]['creation'] or parent_state['wait_result'] != 258:
                raise ValueError('parent_identity_unknown')
            handle = self.query.open(pid); state = self.query.state(handle)
            if state['pid'] != pid or state['creation_filetime'] < parent_state['creation_filetime']:
                raise ValueError('identity_mismatch')
            # Re-read the parent relationship after opening, not just an old PID.
            if self.query.snapshot().get(pid) != parent:
                raise ValueError('identity_mismatch')
            self.objects[pid] = {'handle': handle, 'owned_handle': True,
                                 'creation': state['creation_filetime'], 'role': role}
            self.event('identity_bound', role=role, **state)
            return True
        except (OSError, ValueError):
            self.issues.add('descendant_identity_unknown')
            if handle is not None:
                self.query.close(handle)
            return False

    def evidence(self):
        with self.lock:
            states = []
            for pid, item in self.objects.items():
                try:
                    state = self.query.state(item['handle'])
                    if state['pid'] != pid or state['creation_filetime'] != item['creation']:
                        raise ValueError('identity_mismatch')
                    states.append({'role': item['role'], **state})
                except (OSError, ValueError):
                    self.issues.add('retained_handle_query_failed')
            result={'scope': 'observed_identity_bound_processes', 'coverage': 'snapshot_best_effort',
                    'tree_complete': False, 'worker_identity_bound': self.worker_pid is not None,
                    'all_observed_exited': bool(states) and len(states) == len(self.objects) and
                                           all(state['wait_result'] == 0 for state in states),
                    'issues': sorted(self.issues), 'objects': states}
            scope=getattr(self.process,'scope',None)
            if scope is not None:
                result['observation_issues']=sorted(self.issues)
                # Snapshot omissions are covered by the kernel job. Retained
                # handle failures and inconsistent handshakes still block proof.
                result['issues']=sorted(self.issues-{'snapshot_failed','descendant_identity_unknown','observation_limit','worker_identity_unknown'})
                try:
                    group=scope.query();result['job']=group
                    root=next(item for item in states if item['pid']==self.process.pid)
                    bound=bool(getattr(self.process,'created_suspended',False) and
                        scope.root_creation==root['creation_filetime'] and root['creation_filetime'])
                    no_execute=bound and not self.process.resume_requested and not self.process.resumed and root['wait_result']==0
                    assigned=bound and group['assigned_before_resume'] and group['total_processes']>=1
                    result.update(scope='owned_job_createprocess_descendants' if assigned else 'pre_resume_aborted_no_user_code',
                                  coverage='kernel_job_before_user_code' if assigned else 'retained_suspended_root',
                                  resume_requested=self.process.resume_requested,resumed=self.process.resumed,
                                  tree_complete=bool((assigned or no_execute) and group['active_processes']==0 and
                                      scope_limits_valid(group) and result['all_observed_exited'] and not result['issues']))
                except (OSError,StopIteration,AttributeError,ValueError):
                    result['issues']=sorted(set(result['issues'])|{'job_exit_query_failed'})
            return result

    def ready_for_idle(self):
        self.observe()
        with self.lock:
            evidence=self.evidence()
            group=evidence.get('job',{})
            live=any(item['pid']==self.process.pid and item['wait_result']==258 for item in evidence['objects'])
            return bool(self.worker_pid is not None and not self.cancel_started and not evidence['issues'] and
                        evidence.get('resumed') and group.get('assigned_before_resume') and
                        group.get('kill_on_backend_exit') and live)

    def wait_observed(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            self.observe(); result = self.evidence()
            ready=result['tree_complete'] if getattr(self.process,'scope',None) else result['all_observed_exited'] and result['worker_identity_bound']
            if ready or time.monotonic() >= deadline:
                return result
            time.sleep(min(.05, max(0, deadline - time.monotonic())))

    def live_launcher(self):
        evidence = self.evidence()
        return any(item['role'] in ('launcher', 'worker') and item['pid'] == self.process.pid and
                   item['wait_result'] == 258 for item in evidence['objects'])

    def close(self):
        with self.lock:
            if not self.closed:
                for item in self.objects.values():
                    if item['owned_handle']:
                        self.query.close(item['handle'])
                self.closed = True

def asr_process_may_be_alive(process, observer=None):
    """Check only retained handles. A failed query cannot clear a live owner."""
    try:
        if process.poll() is None:
            return True
        scope = getattr(process, 'scope', None)
        if scope is not None and not getattr(scope, 'closed', False) and scope.query()['active_processes'] != 0:
            return True
        observer = observer or getattr(process, '_soundquill_observer', None)
        if observer is not None and not observer.closed:
            with observer.lock:
                states = observer.evidence()['objects']
                return len(states) != len(observer.objects) or any(state['wait_result'] != 0 for state in states)
    except OSError:
        return True
    return False


def close_exited_asr_handles(process, observer=None):
    scope = getattr(process, 'scope', None)
    if scope is not None and not getattr(scope, 'closed', False):
        process.close_owned()
    observer = observer or getattr(process, '_soundquill_observer', None)
    if observer is not None:
        observer.close()


def safe_tool_output(value):
    """Retain recognized tool errors; unrecognized output cannot leak secrets."""
    data = value or b''
    text = data if isinstance(data, str) else data.decode('utf-8', errors='replace')
    if 'access denied' in text.lower() or '拒绝访问' in text:
        return 'access_denied', 'ERROR: Access denied', len(data)
    if 'not found' in text.lower() or '找不到' in text:
        return 'target_not_found', 'Target not found', len(data)
    return ('no_output' if not data else 'unrecognized_output'), '', len(data)
