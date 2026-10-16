"""Desktop stdio lifecycle, using the real API and isolated runtime/data."""
import hashlib,json,os,queue,socket,sqlite3,subprocess,sys,threading,time
from contextlib import contextmanager
from pathlib import Path
import httpx
import pytest

ROOT=Path(__file__).resolve().parents[1]

def start(tmp_path,config=True,code=None,port=0):
    data=tmp_path/'data';data.mkdir(exist_ok=True)
    settings=tmp_path/'runtime.json'
    if config:
        settings.write_text(json.dumps({'asr_python':sys.executable,'nano_model':str(tmp_path),'nano_code':str(tmp_path)}))
    environment=os.environ.copy()
    environment.update(SOUNDQUILL_DATA_DIR=str(data),SOUNDQUILL_CONFIG_PATH=str(settings),PYTHONDONTWRITEBYTECODE='1')
    command=[sys.executable,'-B','-m','backend.desktop','--port',str(port)] if code is None else [sys.executable,'-B','-c',code]
    child=subprocess.Popen(command,cwd=ROOT,env=environment,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    child.stdin.write('start\n');child.stdin.flush()
    lines=queue.Queue()
    threading.Thread(target=lambda:[lines.put(line) for line in child.stdout],daemon=True).start()
    try:
        event=json.loads(lines.get(timeout=10))
    except BaseException:
        child.terminate();child.wait(timeout=5)
        raise
    return child,event,data

def close(child,eof=False):
    if eof:child.stdin.close()
    else:
        child.stdin.write('shutdown\n');child.stdin.flush()
    child.wait(timeout=25)

@contextmanager
def connect(event):
    client=httpx.Client(base_url=event['url'],timeout=5)
    assert client.get('/api/health').json()['desktop_instance']==event['instance']
    bootstrap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'})
    bootstrap.raise_for_status()
    client.headers['X-SoundQuill-Session']=bootstrap.json()['capability']
    try:yield client
    finally:client.close()

def test_desktop_readiness_eof_and_new_start(tmp_path):
    first,event,_=start(tmp_path)
    try:
        assert event['event']=='ready' and event['protocol']==1
        with connect(event) as client:assert client.get('/api/jobs').status_code==200
    finally:close(first,eof=True)
    assert first.returncode==0
    second,fresh,_=start(tmp_path)
    try:assert fresh['event']=='ready' and fresh['instance']!=event['instance']
    finally:close(second)

def test_missing_asr_reports_readable_error_without_stopping_text_service(tmp_path):
    child,event,_=start(tmp_path,config=False)
    try:
        assert event['event']=='ready'
        with connect(event) as client:
            status=client.get('/api/health').json()
            assert status['service_ready'] is True and status['ready'] is False
            assert '指定的本地转写配置' in status['error']
    finally:close(child)
    assert child.returncode==0
    records=[json.loads(line) for line in (tmp_path/'startup-diagnostics/python.jsonl').read_text().splitlines()]
    assert any(row['reason']=='runtime_unavailable' for row in records)
    assert records[-1]['exit_code']==0

def test_port_conflict_never_attaches_or_stops_foreign_listener(tmp_path):
    with socket.socket() as unrelated:
        unrelated.bind(('127.0.0.1',0));unrelated.listen()
        port=unrelated.getsockname()[1]
        child,event,_=start(tmp_path,port=port)
        child.wait(timeout=5)
        assert child.returncode==2 and event['code']=='port_in_use'
        with socket.create_connection(('127.0.0.1',port),timeout=1):pass

def test_close_real_running_owned_probe_then_restart(tmp_path):
    # Controlled slow probe replaces only the command; real API/job/thread/process lifecycle.
    code="""import importlib,sys
m=importlib.import_module('backend.app')
original=m.subprocess.Popen
def slow(command,**kwargs):
    if 'ffprobe' in command[0]:
        return original([sys.executable,'-B','-c','import time; time.sleep(60)'],**kwargs)
    return original(command,**kwargs)
m.subprocess.Popen=slow
sys.argv=['backend.desktop','--port','0']
from backend.desktop import main
raise SystemExit(main())
"""
    child,event,data=start(tmp_path,code=code)
    try:
        with connect(event) as client:
            identifier=client.post('/api/jobs',files={'file':('public-fixture.wav',b'controlled probe fixture')}).json()['id']
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                job=client.get(f'/api/jobs/{identifier}').json()
                if job['stage']=='probing':break
                time.sleep(.02)
            assert job['state']=='running' and job['stage']=='probing'
    finally:close(child)
    assert child.returncode==0
    with sqlite3.connect(data/'soundquill.sqlite3') as db:
        stopped=json.loads(db.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()[0])
    assert stopped['state']=='cancelled' and stopped['exports']==[]
    second,new,_=start(tmp_path)
    try:
        with connect(new) as client:
            assert client.get(f'/api/jobs/{identifier}').json()['state']=='cancelled'
    finally:close(second)

def test_real_completed_public_job_media_exports_survive_restart(tmp_path):
    # Prior real Nano result; no new inference and no invented successful transcript.
    identifier='327bc1446cdb495d8b3ddabe06d811e5'
    original=ROOT/'data'
    if not (original/'soundquill.sqlite3').is_file():
        pytest.skip('The recorded public Nano result is not present on this machine.')
    with sqlite3.connect(original/'soundquill.sqlite3') as db:
        row=db.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()
    if not row:
        pytest.skip('The recorded public Nano result is not present on this machine.')
    metadata=json.loads(row[0])
    assert metadata['state']=='completed'
    data=tmp_path/'data';data.mkdir()
    target=data/identifier;target.mkdir()
    names=['input.mp4','transcript.txt','transcript.srt','transcript.json','transcript.vtt']
    hashes={}
    for name in names:
        payload=(original/identifier/name).read_bytes()
        (target/name).write_bytes(payload)
        hashes[name]=hashlib.sha256(payload).hexdigest()
    with sqlite3.connect(data/'soundquill.sqlite3') as db:
        db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,metadata TEXT NOT NULL)')
        db.execute('INSERT INTO jobs VALUES (?,?)',(identifier,row[0]))
    instances=[]
    for _ in range(2):
        child,event,_=start(tmp_path)
        instances.append(event['instance'])
        try:
            with connect(event) as client:
                assert client.get(f'/api/jobs/{identifier}').json()['state']=='completed'
                for name in names:
                    route='media' if name=='input.mp4' else 'export/'+name.split('.')[-1]
                    response=client.get(f'/api/jobs/{identifier}/{route}')
                    response.raise_for_status()
                    assert hashlib.sha256(response.content).hexdigest()==hashes[name]
                assert client.get(f'/api/jobs/{identifier}/media',headers={'Range':'bytes=0-9'}).status_code==206
        finally:close(child)
    assert instances[0]!=instances[1]
