"""Bind ASR before execution, including nested interpreter launchers."""
import ctypes
import os
import subprocess
import threading
from contextlib import nullcontext
from ctypes import wintypes as W

class BasicAccounting(ctypes.Structure):
    _fields_=[('total_user',ctypes.c_int64),('total_kernel',ctypes.c_int64),
              ('period_user',ctypes.c_int64),('period_kernel',ctypes.c_int64),
              ('page_faults',W.DWORD),('total_processes',W.DWORD),
              ('active_processes',W.DWORD),('terminated_processes',W.DWORD)]

class BasicLimits(ctypes.Structure):
    _fields_=[('process_time',ctypes.c_int64),('job_time',ctypes.c_int64),('flags',W.DWORD),
              ('minimum_working_set',ctypes.c_size_t),('maximum_working_set',ctypes.c_size_t),
              ('active_limit',W.DWORD),('affinity',ctypes.c_size_t),
              ('priority',W.DWORD),('scheduling',W.DWORD)]

class IOCounters(ctypes.Structure):
    _fields_=[(name,ctypes.c_uint64) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]

class ExtendedLimits(ctypes.Structure):
    _fields_=[('basic',BasicLimits),('io',IOCounters),('process_memory',ctypes.c_size_t),
              ('job_memory',ctypes.c_size_t),('peak_process_memory',ctypes.c_size_t),('peak_job_memory',ctypes.c_size_t)]

class OwnershipUnavailable(OSError):
    no_child_created=True

class JobScope:
    def __init__(self, kill_on_backend_exit=False):
        self.api=ctypes.WinDLL('kernel32',use_last_error=True)
        methods={
            'CreateJobObjectW':([ctypes.c_void_p,W.LPCWSTR],W.HANDLE),
            'AssignProcessToJobObject':([W.HANDLE,W.HANDLE],W.BOOL),
            'QueryInformationJobObject':([W.HANDLE,ctypes.c_int,ctypes.c_void_p,W.DWORD,ctypes.POINTER(W.DWORD)],W.BOOL),
            'SetInformationJobObject':([W.HANDLE,ctypes.c_int,ctypes.c_void_p,W.DWORD],W.BOOL),
            'TerminateJobObject':([W.HANDLE,W.UINT],W.BOOL),
            'IsProcessInJob':([W.HANDLE,W.HANDLE,ctypes.POINTER(W.BOOL)],W.BOOL),
            'ResumeThread':([W.HANDLE],W.DWORD),
            'CloseHandle':([W.HANDLE],W.BOOL),
        }
        for name,(arguments,result) in methods.items():
            method=getattr(self.api,name);method.argtypes=arguments;method.restype=result
        self.handle=self.api.CreateJobObjectW(None,None)
        if not self.handle:raise OwnershipUnavailable(ctypes.get_last_error(),'job_create_failed')
        self.assigned=False;self.closed=False;self.root_creation=None
        self.expected_flags=0x2000 if kill_on_backend_exit else 0
        try:
            if self.expected_flags:
                limits=ExtendedLimits()
                limits.basic.flags=self.expected_flags
                if not self.api.SetInformationJobObject(self.handle,9,ctypes.byref(limits),ctypes.sizeof(limits)):
                    raise OwnershipUnavailable(ctypes.get_last_error(),'job_kill_on_close_failed')
            state=self.query()
            if state['active_processes']!=0 or state['total_processes']!=0 or state['limit_flags']!=self.expected_flags:
                raise OwnershipUnavailable('new_job_not_empty_or_expected')
        except Exception as error:
            self.close()
            if isinstance(error,OwnershipUnavailable):raise
            raise OwnershipUnavailable(getattr(error,'winerror',None) or getattr(error,'errno',None),'new_job_query_failed') from error

    def query(self):
        if self.closed:raise OSError('job_handle_closed')
        def info(kind,structure):
            buffer=structure();used=W.DWORD()
            if not self.api.QueryInformationJobObject(self.handle,kind,ctypes.byref(buffer),ctypes.sizeof(buffer),ctypes.byref(used)):
                raise OSError(ctypes.get_last_error(),'job_query_failed')
            if used.value!=ctypes.sizeof(buffer):raise OSError('job_query_length_unconfirmed')
            return buffer
        accounting=info(1,BasicAccounting);limits=info(9,ExtendedLimits)
        flags=limits.basic.flags
        result={'active_processes':accounting.active_processes,
                'total_processes':accounting.total_processes,
                'limit_flags':flags,'no_breakaway_or_kill_on_close':not bool(flags&0x3800),
                'assigned_before_resume':self.assigned}
        if self.expected_flags:
            result['kill_on_backend_exit']=flags==self.expected_flags
        return result

    def assign(self,process_handle):
        if not self.api.AssignProcessToJobObject(self.handle,process_handle):
            raise OSError(ctypes.get_last_error(),'job_assignment_failed')
        member=W.BOOL()
        if not self.api.IsProcessInJob(process_handle,self.handle,ctypes.byref(member)) or not member.value:
            raise OSError(ctypes.get_last_error(),'job_membership_unconfirmed')
        state=self.query()
        if state['active_processes']<1 or not scope_limits_valid(state):
            raise OSError('job_membership_unconfirmed')
        self.assigned=True

    def close(self):
        if not self.closed:
            if not self.api.CloseHandle(self.handle):raise OSError(ctypes.get_last_error(),'job_close_failed')
            self.closed=True

    def terminate_owned_group(self):
        if not self.expected_flags or not self.assigned or not self.api.TerminateJobObject(self.handle,1):
            raise OSError(ctypes.get_last_error(),'owned_job_termination_failed')

def scope_limits_valid(state):
    return state.get('kill_on_backend_exit',state['no_breakaway_or_kill_on_close'])

class SuspendedASRProcess:
    """Small native creation boundary retaining the original primary thread."""
    def __init__(self,command,*,stdout,stderr,stdin,env,creationflags=0,persistent=False,**options):
        import _winapi
        import msvcrt
        if stderr!=subprocess.STDOUT or not (stdin==subprocess.DEVNULL or persistent and hasattr(stdin,'fileno')) or options:
            raise OwnershipUnavailable('unsupported_asr_launch_options')
        if creationflags not in (0,subprocess.CREATE_NO_WINDOW):
            raise OwnershipUnavailable('unsupported_asr_creation_flags')
        self.scope=JobScope(kill_on_backend_exit=True) if persistent else JobScope()
        self.args=command;self.returncode=None
        self._handle=None;self._thread=None;self.pid=None;self.tid=None
        self.resume_requested=False;self.resumed=False;self.launch_error=None;self.launch_winerror=None
        self.created_suspended=True;self.launch_errors=[]
        self._poll_lock=threading.RLock();duplicates=[]
        try:
            with (open(os.devnull,'rb') if stdin==subprocess.DEVNULL else nullcontext(stdin)) as incoming_stream:
                current=_winapi.GetCurrentProcess()
                def duplicate(stream):
                    handle=_winapi.DuplicateHandle(current,msvcrt.get_osfhandle(stream.fileno()),
                        current,0,True,_winapi.DUPLICATE_SAME_ACCESS)
                    duplicates.append(handle);return handle
                incoming=duplicate(incoming_stream);outgoing=duplicate(stdout)
                startup=subprocess.STARTUPINFO()
                startup.dwFlags|=subprocess.STARTF_USESTDHANDLES
                startup.hStdInput=incoming;startup.hStdOutput=outgoing;startup.hStdError=outgoing
                startup.lpAttributeList={'handle_list':duplicates[:]}  # No job/process handles inherited.
                result=_winapi.CreateProcess(os.fspath(command[0]),subprocess.list2cmdline([os.fspath(item) for item in command]),
                    None,None,True,creationflags|0x4|0x400|0x80000,env,None,startup)
                self._handle,self._thread,self.pid,self.tid=result
            try:self.scope.assign(self._handle)
            except BaseException as error:self.mark_launch_error('job_assignment_failed',getattr(error,'winerror',None) or getattr(error,'errno',None))
        except BaseException as error:
            if self._handle is None:
                self.scope.close()
                raise OwnershipUnavailable(getattr(error,'winerror',None) or getattr(error,'errno',None),'process_create_failed') from error
            # Once a process exists, every failure returns its suspended owner.
            self.mark_launch_error('post_create_failed',getattr(error,'winerror',None) or getattr(error,'errno',None))
        finally:
            for handle in duplicates:
                try:_winapi.CloseHandle(handle)
                except BaseException as error:
                    if self._handle is not None:
                        self.mark_launch_error('inherited_handle_close_failed',getattr(error,'winerror',None) or getattr(error,'errno',None))

    def mark_launch_error(self,category,winerror=None):
        self.launch_errors.append({'category':category,'winerror':winerror})
        if self.launch_error is None:self.launch_error=category;self.launch_winerror=winerror

    def resume_owned(self):
        if self.launch_error or not self.scope.assigned or self.resume_requested:
            raise OSError('owned_launch_not_ready')
        self.resume_requested=True
        previous=self.scope.api.ResumeThread(self._thread)
        if previous!=1:
            self.mark_launch_error('resume_unconfirmed',ctypes.get_last_error() if previous==0xffffffff else None)
            raise OSError('resume_unconfirmed')
        self.resumed=True
        if not self.scope.api.CloseHandle(self._thread):
            self.mark_launch_error('thread_handle_close_failed',ctypes.get_last_error())
            raise OSError('thread_handle_close_failed')
        self._thread=None

    def poll(self):
        import _winapi
        with self._poll_lock:
            if self.returncode is None:
                result=_winapi.WaitForSingleObject(self._handle,0)
                if result==0:self.returncode=_winapi.GetExitCodeProcess(self._handle)
                elif result!=258:raise OSError(ctypes.get_last_error(),'owned_process_query_failed')
            return self.returncode

    def wait(self,timeout=None):
        import _winapi
        result=_winapi.WaitForSingleObject(self._handle,_winapi.INFINITE if timeout is None else max(0,int(timeout*1000)))
        if result==258:raise subprocess.TimeoutExpired(self.args,timeout)
        if result!=0:raise OSError('owned_process_wait_failed')
        return self.poll()

    def terminate(self):
        raise OSError('alternate_asr_termination_forbidden')
    kill=terminate

    def terminate_suspended(self):
        import _winapi
        if not self.created_suspended or self.resume_requested:
            raise OSError('owned_process_may_have_executed')
        _winapi.TerminateProcess(self._handle, 1)

    def close_owned(self):
        if self.poll() is None:raise OSError('owned_process_still_alive')
        state=self.scope.query()
        never_executed=self.created_suspended and not self.resume_requested and not self.resumed
        if (not self.scope.assigned and not never_executed) or state['active_processes']!=0 or not scope_limits_valid(state):
            raise OSError('owned_group_exit_unconfirmed')
        if self._thread is not None:self.scope.api.CloseHandle(self._thread);self._thread=None
        self.scope.close()
        if self._handle is not None:self.scope.api.CloseHandle(self._handle);self._handle=None
