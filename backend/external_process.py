"""Launch external tools outside the frozen application's DLL search context."""
import os,sys,subprocess,threading
from pathlib import Path
_launch_lock=threading.RLock()
def _windows_frozen():return os.name=='nt' and bool(getattr(sys,'frozen',False))
def _dll_api():
    import ctypes
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.GetDllDirectoryW.argtypes=[ctypes.c_uint32,ctypes.c_wchar_p];api.GetDllDirectoryW.restype=ctypes.c_uint32
    api.SetDllDirectoryW.argtypes=[ctypes.c_wchar_p];api.SetDllDirectoryW.restype=ctypes.c_int
    return api
def _get_directory():
    import ctypes
    api=_dll_api();size=api.GetDllDirectoryW(0,None)
    if not size:return None
    buffer=ctypes.create_unicode_buffer(size+1);api.GetDllDirectoryW(len(buffer),buffer);return buffer.value or None
def _set_directory(value):
    if not _dll_api().SetDllDirectoryW(value):raise OSError('无法恢复外部程序的DLL搜索环境。')
def child_environment(environment):
    result=dict(environment)
    root=getattr(sys,'_MEIPASS',None)
    if root:
        base=os.path.normcase(os.path.abspath(str(root)))
        def bundled(entry):
            path=os.path.normcase(os.path.abspath(entry.strip('"')))
            return path==base or path.startswith(base+os.sep)
        result['PATH']=os.pathsep.join(entry for entry in result.get('PATH','').split(os.pathsep) if entry and not bundled(entry))
    for key in ('_PYI_APPLICATION_HOME_DIR','_PYI_ARCHIVE_FILE','_PYI_PARENT_PROCESS_LEVEL','_PYI_SPLASH_IPC'):
        result.pop(key,None)
    return result
def spawn(command,*,external,process_factory=None,**options):
    # All process creations through this boundary serialize the brief global
    # DLL switch, including bundled helpers that retain their normal context.
    with _launch_lock:
        factory=process_factory or subprocess.Popen
        if not external or not _windows_frozen():return factory(command,**options)
        options['env']=child_environment(options.get('env',os.environ))
        original=_get_directory();child=None;creation_error=None
        try:
            _set_directory(None)
            child=factory(command,**options)
            return child
        except BaseException as error:
            creation_error=error
            raise
        finally:
            try:_set_directory(original)
            except OSError as restoration_error:
                if child is not None:
                    if hasattr(child,'mark_launch_error'):
                        child.mark_launch_error('dll_restore_failed')
                        return child  # Retained suspended owner; never resume or fallback kill.
                    child.terminate();child.wait(timeout=5)
                elif getattr(creation_error,'no_child_created',False):
                    # Restoration failure cannot erase established no-child
                    # evidence. No process owner exists to terminate here.
                    raise creation_error from restoration_error
                raise
