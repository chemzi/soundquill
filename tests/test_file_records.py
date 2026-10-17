"""Focused ingestion failure and late-registration regressions; synthetic only."""
from test_analysis import analysis


def test_failed_native_copy_cleans_only_new_app_copy_and_keeps_original(analysis, monkeypatch):
    module, _, client, _, _, _, calls, root = analysis
    original=root/'public-synthetic.wav'
    original.write_bytes(b'synthetic media; no decoder is invoked')
    before={path.name for path in root.iterdir() if path.is_dir()}
    monkeypatch.setattr(module,'require_asr',lambda provider:None)
    def failed_copy(source,target,provenance):
        target.write_bytes(b'incomplete managed copy')
        raise OSError('synthetic target refused the remaining bytes')
    monkeypatch.setattr(module,'copy_native_source',failed_copy)
    response=client.post('/api/jobs/import-media',json={'path':str(original)})
    assert response.status_code==400 and 'synthetic target refused' in response.json()['detail']
    assert original.read_bytes()==b'synthetic media; no decoder is invoked'
    assert {path.name for path in root.iterdir() if path.is_dir()}==before
    assert len(client.get('/api/jobs').json())==2
    assert calls==[]


def test_delete_winning_after_summary_read_prevents_late_worker_registration(analysis,monkeypatch):
    module, _, client, ids, _, _, calls, _=analysis
    identifier=ids[0]
    lookup=module.lookup
    first=True
    launched=[]
    def raced_lookup(value):
        nonlocal first
        result=lookup(value)
        if first:
            first=False
            module.delete_file_record(value)
        return result
    monkeypatch.setattr(module,'lookup',raced_lookup)
    monkeypatch.setattr(module,'LOCAL_SUMMARY_ENABLED',True)
    monkeypatch.setattr(module,'process_summary',lambda run:launched.append(run))
    response=client.post(f'/api/jobs/{identifier}/summary')
    assert response.status_code==404
    assert identifier not in module.summary_runs and launched==[]
    assert calls==[]
