import json
from backend.startup_diagnostics import record
def test_startup_log_rejects_unstructured_secret_or_text_and_keeps_categories(tmp_path,monkeypatch):
    monkeypatch.setenv('SOUNDQUILL_DIAGNOSTICS_DIR',str(tmp_path))
    record('Authorization synthetic-secret','private synthetic text','token')
    record('lifespan_start','lifespan_start_failed',2)
    text=(tmp_path/'python.jsonl').read_text();rows=[json.loads(line) for line in text.splitlines()]
    assert 'Authorization' not in text and 'synthetic-secret' not in text and 'private synthetic text' not in text and 'token' not in text
    assert rows[0]['stage']==rows[0]['reason']=='unknown' and rows[0]['exit_code'] is None
    assert rows[1]['reason']=='lifespan_start_failed' and rows[1]['exit_code']==2
