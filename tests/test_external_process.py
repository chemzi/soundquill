import os,sys,time,threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from backend import external_process as module
def setup(monkeypatch):
    state={'directory':'frozen-root','inside':0,'maximum':0};calls=[]
    monkeypatch.setattr(module,'_windows_frozen',lambda:True)
    monkeypatch.setattr(module,'_get_directory',lambda:state['directory'])
    def set_directory(value):state['directory']=value;calls.append(value)
    monkeypatch.setattr(module,'_set_directory',set_directory)
    return state,calls
def test_external_spawn_resets_and_restores_on_success_and_spawn_failure(monkeypatch):
    state,calls=setup(monkeypatch)
    def success(*args,**kwargs):assert state['directory'] is None;return object()
    monkeypatch.setattr(module.subprocess,'Popen',success)
    module.spawn(['external'],external=True,env={'PATH':'system'})
    assert state['directory']=='frozen-root' and calls==[None,'frozen-root']
    def failure(*args,**kwargs):assert state['directory'] is None;raise OSError('synthetic failure')
    monkeypatch.setattr(module.subprocess,'Popen',failure)
    with pytest.raises(OSError):module.spawn(['external'],external=True)
    assert state['directory']=='frozen-root'
def test_serial_creation_and_bundled_helper_context(monkeypatch):
    state,calls=setup(monkeypatch)
    def create(*args,**kwargs):
        expected='frozen-root' if args[0][0]=='bundled' else None
        assert state['directory']==expected;state['inside']+=1;state['maximum']=max(state['maximum'],state['inside']);time.sleep(.02);assert state['directory']==expected;state['inside']-=1;return object()
    monkeypatch.setattr(module.subprocess,'Popen',create)
    with ThreadPoolExecutor(4) as pool:list(pool.map(lambda name:module.spawn([name],external=name!='bundled'),['external','bundled','external','bundled']))
    assert state['maximum']==1 and state['directory']=='frozen-root'
def test_restore_failure_reclaims_created_child(monkeypatch):
    state,calls=setup(monkeypatch);stopped=[]
    class Child:
        def terminate(self):stopped.append('terminate')
        def wait(self,timeout):stopped.append('wait')
    monkeypatch.setattr(module.subprocess,'Popen',lambda *a,**k:Child())
    def setter(value):
        if value=='frozen-root':raise OSError('synthetic restoration failure')
        state['directory']=value
    monkeypatch.setattr(module,'_set_directory',setter)
    with pytest.raises(OSError):module.spawn(['external'],external=True)
    assert stopped==['terminate','wait']
def test_child_env_is_copy_and_only_bundle_paths_and_internal_flags_are_removed(monkeypatch,tmp_path):
    root=tmp_path/'bundle';monkeypatch.setattr(sys,'_MEIPASS',str(root),raising=False)
    original={'PATH':os.pathsep.join([str(root),str(root/'libs'),str(tmp_path/'user')]),'_PYI_ARCHIVE_FILE':'bundle','UNCHANGED':'value'};saved=original.copy()
    clean=module.child_environment(original)
    assert clean['PATH']==str(tmp_path/'user') and '_PYI_ARCHIVE_FILE' not in clean and clean['UNCHANGED']=='value' and original==saved
