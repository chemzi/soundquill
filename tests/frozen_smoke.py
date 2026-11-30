"""Exercise the relocated frozen backend and its served assets with synthetic data."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]


def smoke(payload):
    with tempfile.TemporaryDirectory(prefix='SoundQuill-') as temp:
        home = Path(temp)/'听见 用户数据'
        data = home/'data'
        data.mkdir(parents=True)
        local = Path(temp)/'听见 安装位置'
        shutil.copytree(payload, local)
        runtime = home/'runtime.json'
        runtime.write_text(json.dumps(dict(asr_python=sys.executable,nano_model=str(home),nano_code=str(home))),
                           encoding='utf-8')
        blocked = dict(id='a'*32, asr_attempt_id='b'*32, state='failed', stage='failed', exports=[],
                       name='Synthetic cancellation.wav', extension='.wav', provider='nano',
                       error='Synthetic cancellation timed out', asr_exit_guard_pending=True, asr_exit_unconfirmed=True)
        media = data/blocked['id']
        media.mkdir()
        (media/'input.wav').write_bytes(b'Synthetic retained input')
        gates = data/'asr-gates'
        gates.mkdir()
        audit = gates/(blocked['asr_attempt_id']+'.json')
        audit.write_text(json.dumps(dict(status='pending', reason='process_scope_unconfirmed',
                                         job_id=blocked['id'], attempt_id=blocked['asr_attempt_id'])), encoding='utf-8')
        database = data/'soundquill.sqlite3'
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute('CREATE TABLE analysis_settings(id INTEGER PRIMARY KEY,document TEXT NOT NULL)')
            connection.execute('INSERT INTO analysis_settings VALUES (1,?)',
                               (json.dumps(dict(input_budget_bytes=13000,max_output_bytes=65540,auto_start=False)),))
            connection.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, metadata TEXT NOT NULL)')
            connection.execute('INSERT INTO jobs VALUES (?,?)', (blocked['id'], json.dumps(blocked)))
        env = dict(os.environ,SOUNDQUILL_APP_HOME=str(home),SOUNDQUILL_DATA_DIR=str(data),
                   SOUNDQUILL_CONFIG_PATH=str(runtime),SOUNDQUILL_DIAGNOSTICS_DIR=str(home/'diagnostics'),
                   SOUNDQUILL_ENGINE_HINTS_HOME=str(home),LOCALAPPDATA=str(home),USERPROFILE=str(home),
                   MODELSCOPE_CACHE=str(home/'modelscope'),HF_HUB_CACHE=str(home/'huggingface'))
        with (home/'backend-stderr.txt').open('w+',encoding='utf-8') as stderr, subprocess.Popen(
            [str(local/'soundquill-backend.exe'),'--port','0'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=stderr,env=env,cwd=temp,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:
                first_line = queue.Queue()
                threading.Thread(target=lambda:first_line.put(process.stdout.readline()),daemon=True).start()
                process.stdin.write('start\n')
                process.stdin.flush()
                try:
                    line = first_line.get(timeout=30)
                except queue.Empty:
                    line = ''
                if not line:
                    stderr.seek(0)
                    raise RuntimeError('冻结后端未在时限内返回就绪事件。\n'+stderr.read()[-4000:])
                event = json.loads(line)
                assert event['event']=='ready',event
                headers = {}

                def request(path,body=None,extra_headers=None,method=None):
                    raw = json.dumps(body,ensure_ascii=False).encode('utf-8') if body is not None else None
                    options = {**headers,**(extra_headers or {})}
                    if raw is not None:
                        options['Content-Type'] = 'application/json'
                    with urlopen(Request(event['url']+path,data=raw,headers=options,method=method),timeout=10) as response:
                        return response.read()

                health = json.loads(request('/api/health'))
                version = json.loads((ROOT/'package.json').read_text(encoding='utf-8'))['version']
                assert health['version']==version and health['service_ready'],health
                try:
                    request('/api/models')
                    raise AssertionError('Model setup accepted an unauthenticated request')
                except HTTPError as error:
                    assert error.code == 401
                session = json.loads(request('/api/session',{},{
                    'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'}))
                headers['X-SoundQuill-Session'] = session['capability']
                models = json.loads(request('/api/models'))
                assert [model['id'] for model in models['models']] == ['sensevoice-small','fun-asr-nano']
                assert all(model['download']['available'] for model in models['models'])
                try:
                    request('/api/models/download',{'model':'sensevoice-small','source':'huggingface','consent':False})
                    raise AssertionError('Model download accepted a request without consent')
                except HTTPError as error:
                    assert error.code == 400
                job_path = '/api/jobs/'+blocked['id']
                assert json.loads(request(job_path))['asr_recovery']['status']=='unconfirmed'
                assert not json.loads(request(job_path+'/resume-info'))['available']
                unlocked = json.loads(request(job_path+'/asr-recovery/clear', method='POST'))
                assert unlocked['state']=='failed' and unlocked['error']==blocked['error']
                assert unlocked['asr_recovery']['status']=='user_cleared'
                assert json.loads(audit.read_text(encoding='utf-8'))['status']=='user_cleared'
                assert json.loads(request(job_path+'/resume-info'))['available']
                assert json.loads(request(job_path, method='DELETE'))['status']=='deleted'
                assert (media/'input.wav').is_file()
                cfg = json.loads(request('/api/settings/analysis'))
                assert cfg['input_budget_bytes']==1048576 and cfg['max_output_bytes']==65540
                assert cfg['auto_start'] is False and not cfg['configured']
                with closing(sqlite3.connect(database)) as connection:
                    saved = json.loads(connection.execute('SELECT document FROM analysis_settings WHERE id=1').fetchone()[0])
                assert 'input_budget_bytes' not in saved and saved['max_output_bytes']==65540
                text = '这是检查安装包的合成原文。仅验证本地阅读。'
                job = json.loads(request('/api/jobs/import-transcript',dict(
                    format='auto',name='Synthetic installer test',text=text)))
                assert job['input_source']['format']=='plain' and job['state']=='completed'
                reader = json.loads(request('/api/jobs/'+job['id']+'/reader'))
                assert reader['analysis'] is None
                assert reader['source']['layout'].startswith('source-dag-v2/')
                assert reader['source']['units'][0]['full']==text
                assert reader['budget']['normalRequests']==3 and reader['budget']['maxRequests']==6

                dist = ROOT/'dist'
                files = sorted(path for path in dist.rglob('*') if path.is_file())
                assert {'index.html','reader.html'} <= {path.name for path in files}
                for asset in files:
                    url = '/' if asset.name=='index.html' else '/'+asset.relative_to(dist).as_posix()
                    assert request(url)==asset.read_bytes(),url
                assert not (local/'_internal/data').exists()
                for module in ('asr_worker.py', 'asr_checkpoint.py', 'asr_pause_boundary.py', 'windows_asr_job.py'):
                    assert (local/'_internal/workers'/module).read_bytes() == (ROOT/'backend'/module).read_bytes()
            finally:
                if process.poll() is None:
                    try:
                        process.stdin.write('shutdown\n')
                        process.stdin.flush()
                        process.wait(timeout=25)
                    except (BrokenPipeError,subprocess.TimeoutExpired):
                        process.kill()
                        process.wait(timeout=5)
            assert process.returncode==0
    return dict(passed=True,version=version,service_ready=True,relocated=True,user_data_outside_install=True,
                asr_manual_recovery=True,legacy_input_budget_migrated=True,synthetic_plain_import=True,reader_v2_source=True,
                served_frontend_files_equal=len(files),session_gated_model_setup=True,download_requires_consent=True,
                inference=False,shutdown_exit_code=0)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--payload',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    report = smoke(args.payload)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
