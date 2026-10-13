import builtins
import importlib
import json
import os
import sys
import threading
from pathlib import Path
import pytest
from backend import process_diagnostics

def rows(folder):
    return [json.loads(line) for line in (folder/'process-events.jsonl').read_text().splitlines()]

def fixture(tmp_path):
    module = importlib.import_module('backend.app')
    job = {'folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event()}
    return module, job

def test_creation_boundary_and_file_output_are_observable(tmp_path, monkeypatch):
    module,job = fixture(tmp_path)
    persisted = []
    class Process:
        pid=43210
        returncode=0
        def poll(self):return 0
    def spawn(command,**options):
        assert job['stage']=='starting_worker'
        assert [r['event'] for r in rows(tmp_path)]==['creating']
        assert options['stdout'].fileno() >= 0
        assert options['stderr']==module.subprocess.STDOUT
        assert options['stdin']==module.subprocess.DEVNULL
        return Process()
    monkeypatch.setattr(module,'spawn',spawn)
    module.run_process(job,['synthetic-private-argv'],'transcribing',persist=lambda j:persisted.append(j['stage']))
    assert persisted==['starting_worker','transcribing']
    records=rows(tmp_path)
    assert [r['event'] for r in records]==['creating','created','exited']
    assert records[-1]['pid']==43210 and records[-1]['exit_code']==0 and records[-1]['reason']=='normal_exit'
    assert job['process'] is None
    assert 'synthetic-private-argv' not in (tmp_path/'process-events.jsonl').read_text()

def test_launch_failure_never_claims_started_or_logs_exception_text(tmp_path,monkeypatch):
    module,job=fixture(tmp_path)
    def spawn(*args,**kwargs):raise OSError('synthetic-secret path')
    monkeypatch.setattr(module,'spawn',spawn)
    with pytest.raises(OSError):module.run_process(job,['private'],'transcribing',persist=lambda j:None)
    records=rows(tmp_path)
    assert job['stage']=='starting_worker'
    assert [r['event'] for r in records]==['creating','launch_failed']
    assert records[-1]['reason']=='spawn_error' and records[-1]['pid'] is None
    assert 'synthetic-secret' not in (tmp_path/'process-events.jsonl').read_text()

@pytest.mark.parametrize('mode,reason,error', [('nonzero','nonzero_exit',RuntimeError),('timeout','timeout',TimeoutError),('cancel','cancelled',InterruptedError)])
def test_exit_category_and_pid_persist_after_cleanup(tmp_path,monkeypatch,mode,reason,error):
    module,job=fixture(tmp_path)
    class Process:
        pid=43211
        returncode=7 if mode=='nonzero' else None
        def poll(self):
            if mode=='cancel':job['cancel_event'].set()
            return self.returncode
        def terminate(self):self.returncode=1
        def kill(self):self.returncode=-9
        def wait(self,timeout=None):return self.returncode
    monkeypatch.setattr(module,'spawn',lambda *a,**k:Process())
    with pytest.raises(error):module.run_process(job,['private'],'extracting',timeout=-1 if mode=='timeout' else 10,persist=lambda j:None)
    assert rows(tmp_path)[-1]['reason']==reason and rows(tmp_path)[-1]['pid']==43211
    assert rows(tmp_path)[-1]['exit_code'] is not None and job['process'] is None

def test_persistence_failure_reclaims_started_child(tmp_path,monkeypatch):
    module,job=fixture(tmp_path)
    class Process:
        pid=43212
        returncode=None
        def poll(self):return self.returncode
        def terminate(self):self.returncode=1
        def wait(self,timeout=None):return self.returncode
    monkeypatch.setattr(module,'spawn',lambda *a,**k:Process())
    persisted=[]
    def persist(j):
        persisted.append(j['stage'])
        if len(persisted)==2:raise OSError('synthetic disk failure')
    with pytest.raises(OSError):module.run_process(job,['private'],'extracting',persist=persist)
    assert rows(tmp_path)[-1]['reason']=='state_error' and rows(tmp_path)[-1]['exit_code']==1
    assert job['process'] is None

def test_diagnostic_fields_are_allowlisted_and_flushed(tmp_path,monkeypatch):
    flushes=[]
    monkeypatch.setattr(process_diagnostics.os,'fsync',lambda fd:flushes.append(fd))
    process_diagnostics.record(tmp_path,'secret stage','private text',pid='token',exit_code=True,reason='Authorization')
    record=rows(tmp_path)[0]
    assert record['stage']==record['event']==record['reason']=='unknown'
    assert record['pid'] is None and record['exit_code'] is None and flushes
    text=(tmp_path/'process-events.jsonl').read_text()
    assert all(value not in text for value in ('secret stage','private text','token','Authorization'))

def test_worker_entry_precedes_argparse_or_heavy_imports(tmp_path,monkeypatch):
    monkeypatch.delenv('SOUNDQUILL_ASR_TRACE_STACK',raising=False)
    source=Path(__file__).resolve().parents[1]/'backend/asr_worker.py'
    monkeypatch.setattr(sys,'argv',['asr_worker.py','--output',str(tmp_path/'raw.json')])
    def guarded(name,*args,**kwargs):
        if name=='argparse':raise RuntimeError('stop before argparse')
        assert name not in ('torch','funasr','soundfile')
        return builtins.__import__(name,*args,**kwargs)
    namespace={'__name__':'__main__','__builtins__':dict(vars(builtins),__import__=guarded)}
    with pytest.raises(RuntimeError,match='stop before argparse'):exec(compile(source.read_text(encoding='utf-8'),str(source),'exec'),namespace)
    entry=json.loads((tmp_path/'asr_entry.json').read_text())
    assert entry['stage']=='python_entry' and entry['pid']==os.getpid()
    assert set(entry)=={'stage','pid','timestamp_unix_ms','attempt_id'}
    assert entry['attempt_id']==''
    assert not (tmp_path/'asr-stacks.txt').exists()

def test_opt_in_stack_timer_is_non_exiting_and_released(tmp_path,monkeypatch):
    import types
    from backend import asr_worker
    calls=[]
    fake=types.SimpleNamespace(enable=lambda **k:calls.append(('enable',k)),
        dump_traceback_later=lambda delay,**k:calls.append(('timer',delay,k)),
        cancel_dump_traceback_later=lambda:calls.append(('cancel',)),
        disable=lambda:calls.append(('disable',)))
    monkeypatch.setitem(sys.modules,'faulthandler',fake)
    stream=asr_worker.start_stack_diagnostics(str(tmp_path/'raw.json'))
    assert calls[1][1]==20 and calls[1][2]['repeat'] is True and calls[1][2]['exit'] is False
    asr_worker.stop_stack_diagnostics(stream)
    assert stream.closed and calls[-2:]==[('cancel',),('disable',)]

def test_stack_setup_failure_closes_its_file(tmp_path,monkeypatch):
    import types
    from backend import asr_worker
    streams=[]
    def fail(**options):streams.append(options['file']);raise RuntimeError('synthetic')
    monkeypatch.setitem(sys.modules,'faulthandler',types.SimpleNamespace(enable=fail))
    with pytest.raises(RuntimeError):asr_worker.start_stack_diagnostics(str(tmp_path/'raw.json'))
    assert streams[0].closed

@pytest.mark.skipif(os.name!='nt',reason='Windows inherited pipe startup regression')
def test_asr_starts_while_owner_stdin_reader_remains_blocked(tmp_path):
    import ctypes,msvcrt
    from ctypes import wintypes
    module,job=fixture(tmp_path)
    python=os.environ.get('SOUNDQUILL_TEST_ASR_PYTHON',sys.executable)
    assert Path(python).is_file()
    script=tmp_path/'no_model.py';entry=tmp_path/'entry.json'
    script.write_text("import json,os,sys\nwith open(sys.argv[1],'w') as f:\n f.write(json.dumps({'pid':os.getpid()}));f.flush();os.fsync(f.fileno())\n",encoding='utf-8')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetStdHandle.argtypes=[wintypes.DWORD];kernel.GetStdHandle.restype=wintypes.HANDLE
    kernel.SetStdHandle.argtypes=[wintypes.DWORD,wintypes.HANDLE];kernel.SetStdHandle.restype=wintypes.BOOL
    original=kernel.GetStdHandle(wintypes.DWORD(-10).value)
    read_fd,write_fd=os.pipe();reader=os.fdopen(read_fd,'rb',buffering=0);writer=os.fdopen(write_fd,'wb',buffering=0)
    reading=threading.Event();released=threading.Event()
    def owner():
        reading.set();reader.read(1);released.set()
    thread=threading.Thread(target=owner,daemon=True);thread.start();assert reading.wait(1)
    try:
        assert kernel.SetStdHandle(wintypes.DWORD(-10).value,wintypes.HANDLE(msvcrt.get_osfhandle(reader.fileno())))
        module.run_process(job,[python,'-B','-u',str(script),str(entry)],'transcribing',timeout=5,persist=lambda j:None)
        assert entry.is_file() and json.loads(entry.read_text())['pid']>0
        assert not released.is_set()  # Worker completed before owner stdin EOF.
        assert rows(tmp_path)[-1]['reason']=='normal_exit' and rows(tmp_path)[-1]['exit_code']==0
    finally:
        kernel.SetStdHandle(wintypes.DWORD(-10).value,original)
        writer.close();thread.join(1);reader.close()
    assert released.is_set()
