"""Real owned local HTTP process; synthetic text, no model or external API."""
from test_desktop_backend import start, close, connect
import json,sqlite3


def test_missing_runtime_keeps_owned_text_service_and_rejects_asr(tmp_path):
    child, event, data = start(tmp_path, config=False)
    try:
        assert event['event'] == 'ready', event
        with connect(event) as client:
            health = client.get('/api/health').json()
            assert health['service_ready'] is True and health['ready'] is False
            assert health['providers'] == [] and health['error']
            response = client.post('/api/jobs/import-transcript', json={
                'format': 'plain', 'text': '合成测试第一行。\n第二行无需音频。', 'name': 'synthetic-only'})
            assert response.status_code == 200
            job = response.json()
            assert job['state'] == 'completed' and len(job['transcript']['segments']) == 2
            assert all(s['start'] is None for s in job['transcript']['segments'])
            before = client.get('/api/jobs').json()
            failed = client.post('/api/jobs', files={'file': ('synthetic.wav', b'not audio')})
            assert failed.status_code == 503 and '本地转写' in failed.json()['detail']
            assert client.get('/api/jobs').json() == before
            assert not list(data.rglob('input.wav'))
            # Only a local settings acknowledgement, not a provider request.
            synthetic_key='SYNTHETIC-NOT-A-REAL-KEY'
            settings=client.post('/api/settings/analysis',json={
                'base_url':'https://example.invalid/v1','model':'synthetic-only','api_key':synthetic_key,
                'max_output_tokens':512,'allow_text_upload':False})
            assert settings.status_code==200 and settings.json()['configured'] is True
            assert 'api_key' not in settings.json() and synthetic_key not in settings.text
            assert client.get('/api/settings/analysis').json()['max_output_tokens']==512
            bad=client.post('/api/settings/analysis',json={
                'base_url':'http://invalid.example','model':'synthetic-only','api_key':synthetic_key})
            assert bad.status_code==400 and synthetic_key not in bad.text
            with sqlite3.connect(data/'soundquill.sqlite3') as db:
                persisted=db.execute('SELECT document FROM analysis_settings WHERE id=1').fetchone()[0]
                assert synthetic_key not in persisted and 'api_key' not in json.loads(persisted)
    finally:
        if child.poll() is None:
            close(child)
    assert child.returncode == 0


def test_missing_runtime_resume_rejects_before_archiving_or_changing_job(tmp_path):
    # A synthetic failed ASR record; no worker or media tools are involved.
    data=tmp_path/'data';data.mkdir()
    identifier='a'*32
    folder=data/identifier;folder.mkdir()
    (folder/'input.wav').write_bytes(b'synthetic-not-audio')
    original={'id':identifier,'state':'failed','stage':'failed','provider':'nano','extension':'.wav',
              'storage_root':str(data),'exports':[],'error':'synthetic stopped record'}
    with sqlite3.connect(data/'soundquill.sqlite3') as db:
        db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,metadata TEXT NOT NULL)')
        db.execute('INSERT INTO jobs VALUES (?,?)',(identifier,json.dumps(original)))
    child,event,_=start(tmp_path,config=False)
    try:
        with connect(event) as client:
            rejected=client.post(f'/api/jobs/{identifier}/resume')
            assert rejected.status_code==503
            assert client.get(f'/api/jobs/{identifier}').json()['state']=='failed'
            assert not (folder/'asr-attempts').exists()
    finally:close(child)
