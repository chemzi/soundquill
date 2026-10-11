"""Real loopback server restart, persisted history and capability expiry; no ASR."""
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
import httpx

def test_real_process_restart_retains_history_and_expires_session(tmp_path):
    root=Path(__file__).resolve().parents[1]
    config=tmp_path/'runtime.json'
    config.write_text(json.dumps({'asr_python':sys.executable,'nano_model':str(tmp_path),'nano_code':str(tmp_path)}))
    data=tmp_path/'data';data.mkdir()
    environment=os.environ.copy()
    environment.update(SOUNDQUILL_DATA_DIR=str(data),SOUNDQUILL_CONFIG_PATH=str(config),PYTHONDONTWRITEBYTECODE='1')
    with socket.socket() as socket_owner:
        socket_owner.bind(('127.0.0.1',0))
        port=socket_owner.getsockname()[1]
    origin=f'http://127.0.0.1:{port}'
    def start():
        child=subprocess.Popen([sys.executable,'-B','-m','uvicorn','backend.app:app','--host','127.0.0.1',
                                '--port',str(port),'--no-access-log'],
                               cwd=root,env=environment,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                assert child.poll() is None, 'Isolated server exited before readiness'
                try:
                    if httpx.get(origin+'/api/health',timeout=.5).status_code==200:return child
                except httpx.HTTPError:pass
                time.sleep(.05)
            raise AssertionError('Isolated server readiness timeout')
        except BaseException:
            child.terminate();child.wait(timeout=10)
            raise
    def session(client):
        # Explicit allowlisted browser-origin bootstrap; port is unrelated to Host validation.
        response=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'})
        response.raise_for_status()
        return response.json()['capability']
    first=start()
    try:
        with httpx.Client(base_url=origin,timeout=10) as client:
            old=session(client)
            client.headers['X-SoundQuill-Session']=old
            job=client.post('/api/jobs',files={'file':('corrupt.wav',b'not audio')}).json()
            identifier=job['id']
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                job=client.get(f'/api/jobs/{identifier}').json()
                if job['state']=='failed':break
                time.sleep(.05)
            assert job['error']=='文件损坏或格式无法解析。'
            # Persist an interrupted-job fixture; not a claim of interrupting GPU inference.
            with sqlite3.connect(data/'soundquill.sqlite3') as connection:
                connection.execute('INSERT INTO jobs VALUES (?,?)',('interrupted',json.dumps({'id':'interrupted','state':'running','exports':[]})))
    finally:
        first.terminate();first.wait(timeout=10)
    second=start()
    try:
        with httpx.Client(base_url=origin,timeout=10) as client:
            assert client.get('/api/jobs',headers={'X-SoundQuill-Session':old}).status_code==401
            fresh=session(client)
            assert fresh!=old
            client.headers['X-SoundQuill-Session']=fresh
            history=client.get('/api/jobs').json()
            persisted=next(row for row in history if row['id']==identifier)
            assert persisted['error']==job['error'] and persisted['state']=='failed'
            interrupted=client.get('/api/jobs/interrupted').json()
            assert interrupted['state']=='failed' and interrupted['exports']==[]
            assert '服务中断' in interrupted['error']
    finally:
        second.terminate();second.wait(timeout=10)
