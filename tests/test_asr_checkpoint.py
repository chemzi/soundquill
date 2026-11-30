"""Synthetic crash/resume, lease and watchdog tests; no model or API requests."""
import importlib
import json
import socket
import sys
import threading
import types
import wave
from pathlib import Path
import pytest
from backend import asr_checkpoint as cp

@pytest.fixture(autouse=True)
def isolated_cancellation_gate(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path)
    monkeypatch.setattr(module,'unconfirmed_asr',{})


def test_atomic_failure_keeps_previous_chunk(tmp_path, monkeypatch):
    store=cp.ChunkStore(tmp_path,{'source':'first','model':'first'})
    old=store.save(0,0,320000,16000,[{'text':'旧结果'}])
    def fail(*args):raise OSError('synthetic replace failure')
    monkeypatch.setattr(cp.os,'replace',fail)
    with pytest.raises(OSError):store.save(0,0,320000,16000,[{'text':'新结果'}])
    assert store.load(0,0,320000,16000)==old
    assert not list(store.root.glob('*.tmp'))


@pytest.mark.skipif(cp.os.name!='nt',reason='Windows sharing conflict')
def test_atomic_replacement_retries_only_bounded_windows_sharing_conflicts(tmp_path,monkeypatch):
    path=tmp_path/'progress.json';cp.atomic_json(path,{'completed':1})
    replace=cp.os.replace;calls=[];sleeps=[]
    def sharing(source,target):
        calls.append(target)
        if len(calls)<3:
            error=PermissionError('synthetic sharing conflict');error.winerror=5;raise error
        return replace(source,target)
    monkeypatch.setattr(cp.os,'replace',sharing);monkeypatch.setattr(cp.time,'sleep',sleeps.append)
    cp.atomic_json(path,{'completed':2})
    assert cp.read_json(path)=={'completed':2} and len(calls)==3 and len(sleeps)==2
    def persistent(*args):
        error=PermissionError('synthetic persistent conflict');error.winerror=32;raise error
    monkeypatch.setattr(cp.os,'replace',persistent)
    with pytest.raises(PermissionError):cp.atomic_json(path,{'completed':3})
    assert cp.read_json(path)=={'completed':2} and len(sleeps)==21


def test_corruption_and_changed_source_or_model_do_not_reuse(tmp_path):
    store=cp.ChunkStore(tmp_path,{'audio':'first','model':'first'})
    for i in range(3):store.save(i,i*320000,320000,16000,[{'text':str(i)}])
    (store.root/'chunk-000001.json').write_text('{broken')
    assert [store.load(i,i*320000,320000,16000) is not None for i in range(3)]==[True,False,True]
    assert cp.durable_count(tmp_path)==2
    for descriptor in ({'audio':'changed','model':'first'},{'audio':'first','model':'changed'}):
        other=cp.ChunkStore(tmp_path,descriptor)
        assert other.load(0,0,320000,16000) is None
    assert (store.root/'chunk-000000.json').exists()


def test_cancel_and_new_attempt_reject_late_worker(tmp_path):
    cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':'a'})
    cp.require_active(tmp_path,'a')
    cp.cancel_attempt(tmp_path,'a')
    with pytest.raises(InterruptedError):cp.require_active(tmp_path,'a')
    cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':'b'})
    cp.require_active(tmp_path,'b')
    with pytest.raises(InterruptedError):cp.require_active(tmp_path,'a')


def test_watchdog_allows_progress_beyond_five_minutes_and_rejects_heartbeats():
    watchdog=cp.ProgressWatchdog(0,'a')
    for i in range(1,301):
        watchdog.observe(i*25,{'attempt_id':'a','stage':'chunk_completed','chunk_index':i},
                         {'attempt_id':'a','completed_chunks':i})
    assert watchdog.completed==300 and watchdog.last_progress==7500
    watchdog.observe(7619,{'attempt_id':'a','stage':'chunk_completed','timestamp_unix_ms':999999},
                     {'attempt_id':'a','completed_chunks':300})
    with pytest.raises(TimeoutError,match='300段'):
        watchdog.observe(7621,{'attempt_id':'a','stage':'chunk_completed'},
                         {'attempt_id':'a','completed_chunks':300})


def test_stale_attempt_cannot_extend_watchdog():
    watchdog=cp.ProgressWatchdog(0,'new')
    with pytest.raises(TimeoutError):
        watchdog.observe(181,{'attempt_id':'old','stage':'model_loaded'},
                         {'attempt_id':'old','completed_chunks':50})


def write_wave(path, seconds=42):
    with wave.open(str(path),'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
        wav.writeframes(b'\0\0'*(16000*seconds))


def fake_worker_runtime(monkeypatch):
    calls=[]
    controls={'fail':2,'loads':0}
    cuda=types.SimpleNamespace(is_available=lambda:True,is_bf16_supported=lambda:False,
        mem_get_info=lambda:(8*1024**3,8*1024**3),
        reset_peak_memory_stats=lambda:None,synchronize=lambda:None,
        max_memory_allocated=lambda:0,max_memory_reserved=lambda:0)
    from contextlib import nullcontext
    monkeypatch.setitem(sys.modules,'torch',types.SimpleNamespace(cuda=cuda,inference_mode=nullcontext,__version__='synthetic'))
    class SoundFile:
        def __init__(self,path):self.source=wave.open(str(path),'rb')
        def __enter__(self):return self
        def __exit__(self,*args):self.source.close()
        def seek(self,frame):self.source.setpos(frame)
        def read(self,count,dtype):return self.source.readframes(count)
    monkeypatch.setitem(sys.modules,'soundfile',types.SimpleNamespace(SoundFile=SoundFile,write=lambda *a,**k:None))
    class Engine:
        def __init__(self,**kwargs):controls['loads']+=1;self.kwargs={'device':'cuda:0'}
        def generate(self,**kwargs):
            calls.append(kwargs)
            if len(calls)==controls['fail']:raise RuntimeError('synthetic mid-job failure')
            return [{'text':'好','timestamps':[{'token':'好','start_time':.1,'end_time':.2}]}]
    funasr=types.ModuleType('funasr');funasr.AutoModel=Engine;funasr.__version__='synthetic'
    utils=types.ModuleType('funasr.utils');installer=types.ModuleType('funasr.utils.install_model_requirements')
    installer.install_requirements=lambda:None;utils.install_model_requirements=installer;funasr.utils=utils
    for name,value in [('funasr',funasr),('funasr.utils',utils),('funasr.utils.install_model_requirements',installer)]:monkeypatch.setitem(sys.modules,name,value)
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,getattr(socket.socket,name))
    monkeypatch.setattr(socket,'create_connection',socket.create_connection)
    return calls,controls


def test_worker_crash_replays_only_missing_chunks_and_complete_cache_skips_model(tmp_path,monkeypatch):
    from backend import asr_worker
    calls,controls=fake_worker_runtime(monkeypatch)
    model=tmp_path/'model';model.mkdir();(model/'config.yaml').write_text('synthetic model')
    (model/'weights.bin').write_bytes(b'original weights')
    config=tmp_path/'config.json';config.write_text(json.dumps({'sensevoice_model':str(model)}))
    audio=tmp_path/'audio.wav';write_wave(audio)
    def run(attempt):
        cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':attempt})
        output=tmp_path/'attempts'/attempt/'raw.json'
        monkeypatch.setattr(sys,'argv',['worker','--config',str(config),'--audio',str(audio),
            '--output',str(output),'--provider','sensevoice','--job-root',str(tmp_path),'--attempt-id',attempt])
        asr_worker.main()
        return cp.read_json(output)
    with pytest.raises(RuntimeError,match='mid-job'):run('a')
    assert cp.durable_count(tmp_path)==1 and len(calls)==2
    controls['fail']=None
    raw=run('b')
    assert len(calls)==4 and raw['resumed_chunks']==1 and len(raw['chunks'])==3
    assert [c['offset'] for c in raw['chunks']]==[0,20,40]
    assert raw['chunks'][-1]['duration']==2
    loads=controls['loads']
    raw=run('c')
    assert raw['resumed_chunks']==3 and controls['loads']==loads and len(calls)==4
    (model/'config.yaml').write_text('changed model config')
    raw=run('d')
    assert raw['resumed_chunks']==0 and len(calls)==7
    assert cp.read_json(tmp_path/'asr_progress.json')['checkpoint_configuration_changed'] is True
    (model/'weights.bin').write_bytes(b'changed weights')
    raw=run('e')
    assert raw['resumed_chunks']==0 and len(calls)==10


@pytest.mark.parametrize('mode',['progress','stall','cancel'])
def test_process_watchdog_cleanup_and_attempt_marker(tmp_path,monkeypatch,mode):
    module=importlib.import_module('backend.app')
    now=[0];job={'folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event(),'asr_attempt_id':'a'}
    cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':'a'})
    class Process:
        pid=12345;returncode=None
        def poll(self):return self.returncode
        def terminate(self):self.returncode=1
        def wait(self,timeout=None):return self.returncode
        def kill(self):self.returncode=-9
    process=Process()
    if mode=='progress':
        monkeypatch.setattr(module,'ObservedASR',lambda *a,**k:None)  # Watchdog-only synthetic process.
    monkeypatch.setattr(module,'spawn',lambda *a,**k:process)
    monkeypatch.setattr(module.time,'monotonic',lambda:now[0])
    def advance(seconds):
        now[0]+=30
        if mode=='progress':
            cp.atomic_json(tmp_path/'asr_stage.json',{'attempt_id':'a','stage':'chunk_completed'})
            cp.atomic_json(tmp_path/'asr_progress.json',{'attempt_id':'a','completed_chunks':now[0]//30})
            if now[0]>=600:process.returncode=0
        elif mode=='cancel':job['cancel_event'].set()
    monkeypatch.setattr(module.time,'sleep',advance)
    if mode=='progress':module.run_process(job,['synthetic'],'transcribing',None,persist=lambda j:None)
    else:
        with pytest.raises(RuntimeError,match='转写超时' if mode=='stall' else '请求取消'):
            module.run_process(job,['synthetic'],'transcribing',None,persist=lambda j:None)
        assert not cp.active_attempt(tmp_path,'a')
    if mode=='progress':
        assert process.returncode is not None and job['process'] is None and job['process_stage'] is None
    else:
        assert process.returncode is None and job['process'] is process and module.asr_blocked()


def test_resume_concurrency_keeps_history_and_hides_old_progress(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'require_asr',lambda provider:provider)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'jobs',{})
    identifier='a'*32;folder=tmp_path/identifier;folder.mkdir();(folder/'input.wav').write_bytes(b'public synthetic')
    cp.atomic_json(folder/'asr_progress.json',{'completed_chunks':42,'total_chunks':301})
    public={'id':identifier,'extension':'.wav','state':'failed','stage':'failed','error':'old timeout','exports':[],
            'progress':{'completed_chunks':42,'total_chunks':301}}
    with module.db() as con:con.execute('INSERT INTO jobs VALUES (?,?)',(identifier,json.dumps(public)))
    assert module.resume_info(identifier)['legacy_unrecoverable_chunks']==42
    # The thread is intentionally parked; a second request must reject queued state.
    class ParkedThread:
        def __init__(self,*a,**k):pass
        def start(self):pass
    real_thread=threading.Thread
    monkeypatch.setattr(module.threading,'Thread',ParkedThread)
    barrier=threading.Barrier(3);results=[]
    def submit():
        barrier.wait()
        try:results.append(module.resume_job(identifier))
        except module.HTTPException as error:results.append(error.status_code)
    threads=[real_thread(target=submit) for _ in range(2)]
    for thread in threads:thread.start()
    barrier.wait()
    for thread in threads:thread.join(timeout=5);assert not thread.is_alive()
    assert results.count(409)==1
    resumed=next(value for value in results if isinstance(value,dict))
    assert resumed['attempt_history'][0]['error']=='old timeout'
    assert 'progress' not in resumed and resumed['exports']==[]
    with pytest.raises(module.HTTPException) as error:module.resume_job(identifier)
    assert error.value.status_code==409
    assert list((folder/'asr-attempts').glob('before-resume-*/asr_progress.json'))


@pytest.mark.parametrize('cancelled',[False,True])
def test_pipeline_reuses_verified_audio_and_cancel_never_publishes_exports(tmp_path,monkeypatch,cancelled):
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'jobs',{})
    source=tmp_path/'input.wav';write_wave(source,1)
    audio=tmp_path/'audio.wav';audio.write_bytes(source.read_bytes())
    cp.atomic_json(tmp_path/'audio-receipt.json',{'source_sha256':cp.file_sha(source),'audio_sha256':cp.file_sha(audio)})
    cp.atomic_json(tmp_path/'probing.log',{'streams':[{'codec_type':'audio'}],'format':{'size':str(source.stat().st_size)}})
    monkeypatch.setattr(module,'runtime_config',lambda:{'asr_python':'synthetic'})
    monkeypatch.setattr(module,'runtime_config_path',lambda:tmp_path/'synthetic-config')
    # This pipeline contract supplies a verified preparation result. Actual
    # receipt/index/frame validation is covered by test_media_integrity.py.
    def prepared(folder,original,media,run,binary,reuse):
        assert reuse and original==source and cp.file_sha(audio)==cp.file_sha(source)
        return audio,tmp_path/'audio-receipt.json',{'duration_s':1,'frames':16000},True
    monkeypatch.setattr(module,'prepare_audio',prepared)
    calls=[]
    def process(job,command,stage,timeout):
        calls.append(stage)
        assert stage=='transcribing' and timeout is None  # Neither probe nor ffmpeg is called.
        output=Path(command[command.index('--output')+1])
        cp.atomic_json(output,{'attempt_id':job['asr_attempt_id'],'chunks':[{'offset':0,'duration':1,
            'output':[{'text':'好','timestamps':[{'token':'好','start_time':.1,'end_time':.2}]}]}],
            'engine':{'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}})
        if cancelled:job['cancel_event'].set()
    monkeypatch.setattr(module,'run_process',process)
    job={'id':'b'*32,'folder':tmp_path,'extension':'.wav','provider':'nano','state':'queued','stage':'queued',
         'reuse_audio':True,'exports':[],'cancel_event':threading.Event(),'lock':threading.RLock(),'process':None}
    module.process_job(job)
    assert calls==['transcribing'] and job['audio_reused'] and job['probe_reused'], job.get('error')
    if cancelled:
        assert job['state']=='cancelled' and job['exports']==[]
        assert not (tmp_path/'raw.json').exists() and not list(tmp_path.glob('transcript.*'))
    else:
        assert job['state']=='completed' and 'srt' in job['exports']
        assert (tmp_path/'transcript.txt').read_text(encoding='utf-8').strip()=='好'


@pytest.mark.skipif(cp.os.name!='nt',reason='Windows owned process-tree regression')
@pytest.mark.parametrize('mode',['cancel','stall'])
def test_real_synthetic_owned_tree_remains_unconfirmed_on_cancel_or_stall(tmp_path,monkeypatch,mode):
    import ctypes
    import time
    module=importlib.import_module('backend.app')
    script=tmp_path/'synthetic_tree.py';pidfile=tmp_path/'child.json';exit_signal=tmp_path/'allow-exit'
    script.write_text("import json,subprocess,sys,time\n"
        "code='import sys,time;from pathlib import Path;deadline=time.monotonic()+20\\nwhile not Path(sys.argv[1]).exists() and time.monotonic()<deadline:time.sleep(.02)'\n"
        "child=subprocess.Popen([sys.executable,'-B','-c',code,sys.argv[2]],creationflags=subprocess.CREATE_NO_WINDOW)\n"
        "with open(sys.argv[1],'w') as target:json.dump({'pid':child.pid},target)\n"
        "child.wait(timeout=25)\n",encoding='utf-8')
    job={'id':'synthetic-tree','folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event(),'asr_attempt_id':'owned'}
    cp.atomic_json(tmp_path/'asr_attempt.json',{'attempt_id':'owned'})
    watchdog=module.ProgressWatchdog
    monkeypatch.setattr(module,'ProgressWatchdog',lambda now,attempt:watchdog(now,attempt,startup_seconds=3))
    failures=[];stop_calls=[]
    def refuse(command,**kwargs):
        stop_calls.append(command)
        return types.SimpleNamespace(returncode=1,stdout=b'',stderr=b'Access is denied.')
    monkeypatch.setattr(module.subprocess,'run',refuse)
    def run():
        try:module.run_process(job,[sys.executable,'-B',str(script),str(pidfile),str(exit_signal)],'transcribing',None)
        except RuntimeError as error:failures.append(error)
    thread=threading.Thread(target=run);thread.start()
    try:
        deadline=time.monotonic()+5
        child=None
        while time.monotonic()<deadline:
            child=cp.read_json(pidfile)
            if child:break
            time.sleep(.02)
        assert child, 'Synthetic owned grandchild failed to start'
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];kernel.OpenProcess.restype=ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong];kernel.WaitForSingleObject.restype=ctypes.c_ulong
        kernel.CloseHandle.argtypes=[ctypes.c_void_p]
        handle=kernel.OpenProcess(0x100000,False,child['pid'])
        assert handle and kernel.WaitForSingleObject(handle,0)==258
        try:
            if mode=='cancel':job['cancel_event'].set()
            thread.join(8)
            assert not thread.is_alive() and job['process'] is not None
            assert len(failures)==1 and ('请求取消' if mode=='cancel' else '转写超时') in str(failures[0])
            assert stop_calls==[['taskkill','/PID',str(job['process'].pid),'/T','/F']]
            assert module.asr_blocked()
            assert kernel.WaitForSingleObject(handle,0)==258
        finally:kernel.CloseHandle(handle)
        assert not cp.active_attempt(tmp_path,'owned')
    finally:
        job['cancel_event'].set()
        exit_signal.touch()
        thread.join(5)
        if job.get('process'):
            process=job['process'];observer=process._soundquill_observer
            assert observer.wait_observed(12)['tree_complete']
            observer.close()
            process.close_owned()


@pytest.mark.skipif(cp.os.name!='nt',reason='Windows taskkill refusal boundary')
def test_tree_refusal_cannot_be_reported_as_successful_cancel(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    job={'folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event(),'asr_attempt_id':'refused'}
    class Process:
        pid=54321;returncode=None;_handle=1
        def poll(self):
            job['cancel_event'].set()
            return self.returncode
        def terminate(self):self.returncode=1
        def wait(self,timeout=None):return self.returncode
    process=Process()
    monkeypatch.setattr(module,'spawn',lambda *a,**k:process)
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:types.SimpleNamespace(returncode=1))
    with pytest.raises(RuntimeError,match='完整进程树退出未确认'):
        module.run_process(job,['synthetic'],'transcribing',None,persist=lambda j:None)
    assert process.returncode is None and job['process'] is process and module.asr_blocked()


def test_owner_shutdown_tree_refusal_survives_parent_exit(tmp_path,monkeypatch):
    module=importlib.import_module('backend.app')
    job={'folder':tmp_path,'lock':threading.RLock(),'cancel_event':threading.Event(),'asr_attempt_id':'shutdown'}
    class Process:
        pid=54322;returncode=1;_soundquill_tree_unconfirmed=True
        def poll(self):return self.returncode
    def spawn(*args,**kwargs):
        job['cancel_event'].set()  # Owner has stopped the parent while closing.
        return Process()
    monkeypatch.setattr(module,'spawn',spawn)
    with pytest.raises(RuntimeError,match='完整进程树退出未确认'):
        module.run_process(job,['synthetic'],'transcribing',None,persist=lambda j:None)
    assert job['process'] is not None and module.asr_blocked()
