"""Bounded trial discovery, repair and actual worker configuration: no engine execution."""
import importlib,json,sys,threading
from pathlib import Path
import pytest
from backend.initialization import RuntimeSetupError
from backend import trial_engine as engine
from test_analysis import analysis

def paths(tmp_path,name='engine'):
    folder=tmp_path/name;folder.mkdir()
    python=folder/'python.exe';python.write_bytes(b'synthetic-not-executed')
    model=folder/'model';model.mkdir();code=folder/'code';code.mkdir()
    return dict(asr_python=str(python),nano_model=str(model),nano_code=str(code))

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=3),encoding='utf-8');return path

def test_first_discovery_uses_ordered_hints_and_engine_whitelist(tmp_path):
    value=paths(tmp_path);value.update(sensevoice_model=str(tmp_path),nano_revision='synthetic',api_key='NEVER-COPY')
    bad=write(tmp_path/'bad.json',{});source=write(tmp_path/'source.json',value);before=source.read_bytes()
    target=tmp_path/'trial/runtime.json'
    actual,status=engine.discover_engine(target,[(bad,'bad'),(source,'legacy')])
    assert actual=={key:value[key] for key in engine.ENGINE_FIELDS if key in value}
    assert 'NEVER-COPY' not in target.read_text() and source.read_bytes()==before
    assert status['engine_source']=='legacy' and not status['engine_fallback']
    saved=target.read_bytes();assert engine.discover_engine(target,[])[0]==actual and target.read_bytes()==saved

def test_invalid_saved_falls_back_without_touching_original(tmp_path):
    source=write(tmp_path/'hints.json',paths(tmp_path));target=tmp_path/'runtime.json';target.write_text('invalid saved bytes')
    actual,status=engine.discover_engine(target,[(source,'bundled')])
    assert actual['asr_python'] and status['engine_fallback'] and '原文件未改动' in status['engine_notice']
    assert target.read_text()=='invalid saved bytes'
    with pytest.raises(RuntimeSetupError,match='手动兜底'):engine.discover_engine(target,[])
    assert target.read_text()=='invalid saved bytes'

def test_candidate_roots_are_finite_and_production_and_explicit_override_stay_strict(tmp_path,monkeypatch):
    from backend import config
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');monkeypatch.delenv('SOUNDQUILL_CONFIG_PATH',raising=False)
    base=tmp_path/'legacy';bundle=tmp_path/'bundle';target=tmp_path/'trial/runtime.json'
    r11=paths(tmp_path,'r11');old=paths(tmp_path,'old');packed=paths(tmp_path,'packed')
    write(base/'SoundQuill-R11/runtime.json',r11);write(base/'SoundQuill/runtime.json',old);write(bundle/'runtime-hints.json',packed)
    monkeypatch.setenv('SOUNDQUILL_ENGINE_HINTS_HOME',str(base));monkeypatch.setattr(config,'ROOT',bundle)
    monkeypatch.setattr(config,'runtime_config_path',lambda:target)
    assert config.runtime_config()['nano_model']==r11['nano_model']
    valid=target.read_bytes();assert config.runtime_config()['nano_model']==r11['nano_model'] and target.read_bytes()==valid
    target.unlink();(base/'SoundQuill-R11/runtime.json').write_text('{}')
    assert config.runtime_config()['nano_model']==old['nano_model']
    target.unlink();(base/'SoundQuill/runtime.json').write_text('{}')
    assert config.runtime_config()['nano_model']==packed['nano_model']
    target.write_text('invalid')
    monkeypatch.setenv('SOUNDQUILL_CONFIG_PATH',str(target))
    with pytest.raises(RuntimeSetupError):config.runtime_config()
    monkeypatch.delenv('SOUNDQUILL_CONFIG_PATH');monkeypatch.delenv('SOUNDQUILL_ASR_TRIAL')
    with pytest.raises(RuntimeSetupError):config.runtime_config()
    assert target.read_text()=='invalid'

def test_manual_quotes_idempotence_optional_fields_and_valid_config_preserved(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');value=paths(tmp_path);target=tmp_path/'runtime.json'
    assert engine.save_first_engine(target,{key:' "'+path+'" ' for key,path in value.items()})['saved']
    write(target,{**value,'nano_revision':'synthetic-keep','sensevoice_model':str(tmp_path)})
    before=target.read_bytes();assert engine.save_first_engine(target,value)['unchanged'] and target.read_bytes()==before
    other=paths(tmp_path,'other')
    with pytest.raises(ValueError,match='未覆盖'):engine.save_first_engine(target,other)
    assert target.read_bytes()==before
    for key,label in engine.LABELS.items():
        with pytest.raises(ValueError,match=label):engine.save_first_engine(tmp_path/'new.json',{**value,key:str(tmp_path/'missing')})

def test_manual_invalid_repair_keeps_backup_and_rollback_restores_original(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');value=paths(tmp_path);target=tmp_path/'runtime.json';target.write_text('bad-original')
    assert engine.save_first_engine(target,value)['repaired']
    assert json.loads(target.read_text())==value
    assert [p.read_text() for p in tmp_path.glob('runtime.invalid-*.json')]==['bad-original']
    target.write_text('bad-again');create=engine._create_engine_file
    def fail(path,value):raise OSError('synthetic failed creation')
    monkeypatch.setattr(engine,'_create_engine_file',fail)
    with pytest.raises(OSError):engine.save_first_engine(target,value)
    assert target.read_text()=='bad-again'
    monkeypatch.setattr(engine,'_create_engine_file',create)
    original_dump=engine.json.dump
    def partial(value,output,**kwargs):output.write('partial');raise OSError('synthetic interrupted write')
    monkeypatch.setattr(engine.json,'dump',partial)
    with pytest.raises(OSError):engine.save_first_engine(target,value)
    assert target.read_text()=='bad-again'
    monkeypatch.setattr(engine.json,'dump',original_dump)

def test_manual_repair_and_health_share_transaction_lock(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');manual=paths(tmp_path,'manual');hint=write(tmp_path/'hint.json',paths(tmp_path,'hint'))
    target=tmp_path/'runtime.json';target.write_text('invalid')
    renamed=threading.Event();release=threading.Event();health_done=threading.Event();result={};original=Path.rename
    def rename(self,destination):
        outcome=original(self,destination)
        if self==target:renamed.set();assert release.wait(3)
        return outcome
    monkeypatch.setattr(Path,'rename',rename)
    saver=threading.Thread(target=lambda:result.update(saved=engine.save_first_engine(target,manual)))
    def check():result['health']=engine.discover_engine(target,[(hint,'hint')]);health_done.set()
    saver.start();assert renamed.wait(3)
    reader=threading.Thread(target=check);reader.start()
    assert not health_done.wait(.1);release.set();saver.join(3);reader.join(3)
    assert not saver.is_alive() and not reader.is_alive()
    assert result['saved']['repaired'] and result['health'][0]==manual and json.loads(target.read_text())==manual

def test_snapshot_is_unique_stable_and_never_copies_unrelated_fields(tmp_path,monkeypatch):
    from backend import config
    value=paths(tmp_path);monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017')
    first=config.worker_config_snapshot({**value,'api_key':'NEVER-COPY'},tmp_path)
    second=config.worker_config_snapshot(value,tmp_path)
    assert first!=second and json.loads(first.read_text())==value and json.loads(second.read_text())==value
    value['nano_model']='later change';assert 'later change' not in first.read_text()
    monkeypatch.delenv('SOUNDQUILL_ASR_TRIAL');original=tmp_path/'production.json';monkeypatch.setattr(config,'runtime_config_path',lambda:original)
    assert config.worker_config_snapshot(value,tmp_path)==original

def test_two_manual_saves_and_backup_failure_preserve_the_winner(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');first=paths(tmp_path,'first');second=paths(tmp_path,'second');target=tmp_path/'runtime.json'
    barrier=threading.Barrier(2)
    def save(value):
        barrier.wait()
        try:return engine.save_first_engine(target,value)
        except ValueError:return {'rejected':True}
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(save,[first,second]))
    assert sum(bool(item.get('saved')) for item in result)==1 and sum(bool(item.get('rejected')) for item in result)==1
    assert json.loads(target.read_text()) in (first,second)
    target.write_text('invalid-before-rename')
    def fail_rename(*args):raise OSError('synthetic failed rename')
    monkeypatch.setattr(Path,'rename',fail_rename)
    with pytest.raises(OSError):engine.save_first_engine(target,first)
    assert target.read_text()=='invalid-before-rename'

def test_actual_asgi_health_manual_save_and_invalid_repair(analysis,monkeypatch):
    from backend import config
    module,service,client,*rest=analysis;tmp_path=rest[-1]
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');monkeypatch.delenv('SOUNDQUILL_CONFIG_PATH',raising=False);monkeypatch.delenv('SOUNDQUILL_ENGINE_HINTS_HOME',raising=False)
    value=paths(tmp_path);bundle=tmp_path/'bundle';write(bundle/'runtime-hints.json',{**value,'api_key':'NEVER-COPY'})
    target=tmp_path/'trial/runtime.json';monkeypatch.setattr(config,'ROOT',bundle);monkeypatch.setattr(config,'runtime_config_path',lambda:target);monkeypatch.setattr(module,'runtime_config_path',lambda:target)
    health=client.get('/api/health').json();assert health['ready'] and health['engine_notice'] and health['providers']==['nano']
    before=target.read_bytes();response=client.post('/api/settings/trial-engine',json={key:'"'+value+'"' for key,value in value.items()})
    assert response.status_code==200 and response.json()['unchanged'] and target.read_bytes()==before
    assert client.post('/api/settings/trial-engine',json={**value,'api_key':'REJECT'}).status_code==400
    target.write_text('invalid')
    assert client.get('/api/health').json()['engine_fallback']
    assert client.post('/api/settings/trial-engine',json=value).json()['repaired']
    assert client.get('/api/health').json()['ready'] and not client.get('/api/health').json()['engine_fallback']
    assert [p.read_text() for p in target.parent.glob('runtime.invalid-*.json')]==['invalid']

def test_disabled_legacy_summary_call_uses_unique_engine_snapshot(tmp_path,monkeypatch):
    from backend import config
    module=importlib.import_module('backend.app');value=paths(tmp_path)
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');monkeypatch.setattr(module,'runtime_config',lambda:value)
    monkeypatch.setattr(module,'gpu_lock',threading.Lock());monkeypatch.setattr(module,'save_summary',lambda run:run)
    captured=[]
    def capture(run,command,stage,timeout,**kwargs):
        target=Path(command[command.index('--config')+1]);captured.append(target)
        assert stage=='summarizing' and json.loads(target.read_text())==value
        raise InterruptedError('CPU capture, legacy route remains disabled')
    monkeypatch.setattr(module,'run_process',capture)
    for _ in range(2):
        module.process_summary(dict(id='synthetic',folder=tmp_path,state='queued',cancel_event=threading.Event(),lock=threading.Lock()))
    assert len(captured)==2 and captured[0]!=captured[1] and module.LOCAL_SUMMARY_ENABLED is False

@pytest.mark.parametrize('policy',['fixed20','pause-safe-v1'])
def test_actual_process_job_fallback_uses_the_same_resolved_snapshot(tmp_path,monkeypatch,policy):
    from backend import config
    from backend.asr_checkpoint import atomic_json
    module=importlib.import_module('backend.app');value=paths(tmp_path);bundle=tmp_path/'bundle';write(bundle/'runtime-hints.json',value)
    target=tmp_path/'trial/runtime.json';target.parent.mkdir();target.write_text('invalid-saved')
    monkeypatch.setenv('SOUNDQUILL_ASR_TRIAL','20261017');monkeypatch.delenv('SOUNDQUILL_CONFIG_PATH',raising=False);monkeypatch.delenv('SOUNDQUILL_ENGINE_HINTS_HOME',raising=False)
    monkeypatch.setattr(config,'ROOT',bundle);monkeypatch.setattr(config,'runtime_config_path',lambda:target)
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'jobs',{});monkeypatch.setattr(module,'unconfirmed_asr',{});monkeypatch.setattr(module,'gpu_lock',threading.Lock())
    assert module.health()['engine_fallback'] and module.health()['ready']
    folder=tmp_path/'job';folder.mkdir();source=folder/'input.wav';source.write_bytes(b'synthetic-no-audio');audio=folder/'audio.wav';audio.write_bytes(b'synthetic')
    atomic_json(folder/'probing.log',{'streams':[{'codec_type':'audio'}],'format':{'size':str(source.stat().st_size)}})
    monkeypatch.setattr(module,'prepare_audio',lambda *a,**k:(audio,folder/'receipt.json',{'duration_s':1,'frames':16000},True))
    monkeypatch.setattr(module.audio_proxy_service,'start',lambda *a,**k:None)
    captured=[]
    def capture(job,command,stage,timeout):
        actual=Path(command[command.index('--config')+1]);captured.append(command)
        assert stage=='transcribing' and command[0]==value['asr_python'] and actual!=target
        assert json.loads(actual.read_text())==value and actual.parent.name==job['asr_attempt_id']
        assert ('--input-boundary-policy' in command)==(policy=='pause-safe-v1')
        raise InterruptedError('no subprocess: actual command captured')
    monkeypatch.setattr(module,'run_process',capture)
    job=dict(id='e'*32,folder=folder,extension='.wav',provider='nano',state='queued',stage='queued',reuse_audio=True,exports=[],cancel_event=threading.Event(),lock=threading.RLock(),process=None)
    if policy!='fixed20':job['input_boundary_policy']=policy
    module.process_job(job)
    assert len(captured)==1 and job['state']=='cancelled' and target.read_text()=='invalid-saved'
