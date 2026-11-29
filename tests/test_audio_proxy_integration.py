"""Actual media preparation with a controlled ASR substitute, not model acceptance."""
import importlib
import json
import threading
from pathlib import Path
import pytest
from backend.audio_proxy import AudioProxyService
from backend.asr_checkpoint import file_sha
from test_audio_proxy import run, wait, tools

@pytest.mark.parametrize('proxy_fails',[False,True])
def test_real_preparation_asr_can_complete_while_proxy_waits(tmp_path,monkeypatch,tools,proxy_fails):
    app=importlib.import_module('backend.app')
    data=tmp_path/'db'; data.mkdir(); monkeypatch.setattr(app,'DATA',data)
    monkeypatch.setattr(app,'runtime_config',lambda:{'asr_python':'fixture-only'})
    folder=tmp_path/'job';folder.mkdir();source=folder/'input.wav'
    run([tools('ffmpeg'),'-v','error','-y','-f','lavfi','-i','sine=sample_rate=48000','-t','1','-c:a','pcm_s16le',str(source)])
    service=AudioProxyService(tools); service.slot.acquire();monkeypatch.setattr(app,'audio_proxy_service',service)
    if proxy_fails:
        from backend.external_process import spawn
        def fail(command,**options):
            if '-c:a' in command:
                command=list(command);command[command.index('-c:a')+1]='intentionally-invalid-codec'
            return spawn(command,**options)
        service.launcher=fail
    original_run=app.run_process;started=[]
    def process(job,command,stage,timeout=300,persist=None):
        if stage!='transcribing':return original_run(job,command,stage,timeout,persist)
        assert service.snapshot(folder)['state']=='queued'
        assert Path(command[command.index('--audio')+1]).name=='audio.wav'
        assert job.get('process') is None
        started.append(True)
        out=Path(command[command.index('--output')+1]);out.write_text(json.dumps({'attempt_id':job['asr_attempt_id'],
            'chunks':[{'offset':0,'duration':1,'output':[{'text':'合成验证','timestamps':[]}]}],
            'engine':{'provider':'fixture-only'}}),encoding='utf-8')
        return out
    monkeypatch.setattr(app,'run_process',process)
    job={'id':'fixture','folder':folder,'extension':'.wav','provider':'nano','state':'queued','stage':'queued',
         'lock':threading.Lock(),'cancel_event':threading.Event(),'process':None,'exports':[]}
    before=file_sha(source)
    try:
        app.process_job(job)
        assert started==[True] and job['state']=='completed' and service.snapshot(folder)['state']=='queued'
        assert (folder/'transcript.txt').read_text(encoding='utf-8').strip()=='合成验证'
        service.slot.release()
        final=wait(service,folder)
        assert final['state']==('failed' if proxy_fails else 'ready')
        assert job['state']=='completed' and job['exports']==['txt','json'] and file_sha(source)==before
    finally:
        if service.slot.locked() and not started:service.slot.release()
        service.shutdown()

def test_proxy_can_be_cancelled_after_asr_completed_without_changing_success(tmp_path,monkeypatch,tools):
    app=importlib.import_module('backend.app');data=tmp_path/'db';data.mkdir();monkeypatch.setattr(app,'DATA',data)
    folder=tmp_path/'done';folder.mkdir();service=AudioProxyService(tools);service.slot.acquire()
    monkeypatch.setattr(app,'audio_proxy_service',service)
    job={'id':'done','folder':folder,'storage_root':str(folder.parent),'extension':'.wav','state':'completed',
         'stage':'completed','exports':['txt'],'transcript':{'text':'保留'},'lock':threading.Lock(),'cancel_event':threading.Event()}
    monkeypatch.setattr(app,'jobs',{'done':job})
    app.save(job)
    try:
        service.start(folder,folder/'missing',{'streams':[{'index':0,'codec_type':'audio','bit_rate':'900000'}]},
                      {'strategy':{'stream_index':0}},folder/'missing')
        response=app.cancel('done')
        assert response['state']=='completed' and response['exports']==['txt']
        assert response['audio_proxy']['state'] in ('cancelling','cancelled')
        assert wait(service,folder)['state']=='cancelled' and not job['cancel_event'].is_set()
    finally:service.slot.release();service.shutdown()
