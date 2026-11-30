"""Job-to-worker opt-in and isolated first-run setup; no models or user data."""
import json,threading
from pathlib import Path
import pytest
from test_analysis import analysis
from backend.asr_options import boundary_policy,worker_boundary_args
from backend.trial_engine import save_first_engine

def test_missing_false_default_job_keeps_identical_worker_arguments(monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_INPUT_BOUNDARY_POLICY','pause-safe-v1')
    assert worker_boundary_args({'provider':'nano'})==[]
    assert worker_boundary_args({'provider':'nano','input_boundary_policy':'fixed20'})==[]
    assert worker_boundary_args({'provider':'sensevoice'})==[]
    with pytest.raises(ValueError):boundary_policy('nano','unknown')
    with pytest.raises(ValueError):boundary_policy('sensevoice','pause-safe-v1')

def test_explicit_mode_is_a_worker_cli_argument_and_survives_resume_copy():
    saved={'provider':'nano','input_boundary_policy':'pause-safe-v1'}
    resumed={**json.loads(json.dumps(saved)),'state':'queued','asr_attempt_id':None}
    assert worker_boundary_args(resumed)==['--input-boundary-policy','pause-safe-v1']

def test_first_engine_setup_accepts_only_explicit_three_paths_and_never_overwrites(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017')
    python=tmp_path/'python.exe';python.write_text('synthetic, not executed')
    model=tmp_path/'model';model.mkdir();code=tmp_path/'code';code.mkdir()
    payload=dict(asr_python=str(python),nano_model=str(model),nano_code=str(code))
    target=tmp_path/'fresh'/'runtime.json'
    with pytest.raises(ValueError):save_first_engine(target,{**payload,'api_key':'NEVER-SAVE'})
    assert not target.exists()
    save_first_engine(target,payload);before=target.read_bytes()
    assert json.loads(before)==payload
    assert save_first_engine(target,payload)['unchanged']
    assert target.read_bytes()==before
    other=tmp_path/'other-model';other.mkdir()
    with pytest.raises(ValueError,match='未覆盖'):save_first_engine(target,{**payload,'nano_model':str(other)})
    assert target.read_bytes()==before
    monkeypatch.delenv('SOUNDQUILL_ASR_TRIAL')
    with pytest.raises(ValueError):save_first_engine(tmp_path/'other.json',payload)

def test_actual_job_and_resume_routes_keep_policy(analysis,monkeypatch):
    module,service,client,*_=analysis
    monkeypatch.setattr(module,'require_asr',lambda provider:provider)
    monkeypatch.setattr(module,'process_job',lambda job:None)
    for params,expected in [('provider=nano','fixed20'),('provider=nano&input_boundary_policy=pause-safe-v1','pause-safe-v1')]:
        response=client.post('/api/jobs?'+params,files={'file':('synthetic.wav',b'no engine execution')})
        assert response.status_code==200,response.text
        value=response.json();assert value.get('input_boundary_policy','fixed20')==expected
        assert worker_boundary_args(value)==([] if expected=='fixed20' else ['--input-boundary-policy',expected])
        job=module.jobs[value['id']];job.update(state='cancelled',stage='cancelled');module.save(job)
        resumed=client.post('/api/jobs/'+value['id']+'/resume')
        assert resumed.status_code==200 and resumed.json().get('input_boundary_policy','fixed20')==expected
    invalid=client.post('/api/jobs?provider=sensevoice&input_boundary_policy=pause-safe-v1',files={'file':('bad.wav',b'not saved')})
    assert invalid.status_code==400

@pytest.mark.parametrize('policy',['fixed20','pause-safe-v1'])
def test_real_process_job_builds_the_selected_worker_command(tmp_path,monkeypatch,policy):
    import importlib
    from backend.asr_checkpoint import atomic_json
    module=importlib.import_module('backend.app')
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'jobs',{})
    monkeypatch.setattr(module,'unconfirmed_asr',{});monkeypatch.setattr(module,'gpu_lock',threading.Lock())
    source=tmp_path/'input.wav';source.write_bytes(b'synthetic PCM preparation stub')
    audio=tmp_path/'audio.wav';audio.write_bytes(source.read_bytes())
    atomic_json(tmp_path/'probing.log',{'streams':[{'codec_type':'audio'}],'format':{'size':str(source.stat().st_size)}})
    monkeypatch.setattr(module,'runtime_config',lambda:{'asr_python':'SYNTHETIC-NOT-EXECUTED'})
    monkeypatch.setattr(module,'runtime_config_path',lambda:tmp_path/'synthetic-config.json')
    monkeypatch.setattr(module,'prepare_audio',lambda *a,**k:(audio,tmp_path/'receipt.json',{'duration_s':1,'frames':16000},True))
    monkeypatch.setattr(module.audio_proxy_service,'start',lambda *a,**k:None)
    commands=[]
    def capture(job,command,stage,timeout):
        assert stage=='transcribing';commands.append(command);raise InterruptedError('CPU command capture; no child started')
    monkeypatch.setattr(module,'run_process',capture)
    job=dict(id='c'*32,folder=tmp_path,extension='.wav',provider='nano',state='queued',stage='queued',reuse_audio=True,
        exports=[],cancel_event=threading.Event(),lock=threading.RLock(),process=None)
    if policy!='fixed20':job['input_boundary_policy']=policy
    module.process_job(job)
    assert len(commands)==1 and str(module.ASR_WORKER) in commands[0]
    command=commands[0]
    assert ('--input-boundary-policy' in command)==(policy!='fixed20')
    if policy!='fixed20':assert command[command.index('--input-boundary-policy')+1]==policy
    assert job['state']=='cancelled'
