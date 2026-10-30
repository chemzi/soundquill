"""Real API in TestClient, isolated synthetic database; never use the running service."""
import sqlite3
from test_analysis import analysis

def test_live_and_historical_get_reader_do_not_persist_or_rehash(analysis,monkeypatch):
    app,service,client,ids,_,_,calls,root=analysis
    identifier=ids[0];job=app.lookup(identifier);job['folder']=root/identifier
    app.jobs[identifier]=job
    original=app.save
    app.save(job)
    before=(root/'soundquill.sqlite3').read_bytes()
    monkeypatch.setattr(app,'save',lambda _:(_ for _ in ()).throw(AssertionError('GET must not save')))
    for _ in range(10):
        assert client.get('/api/jobs/'+identifier).status_code==200
        assert client.get('/api/jobs/'+identifier+'/reader').status_code==200
    assert (root/'soundquill.sqlite3').read_bytes()==before and calls==[]
    app.jobs.pop(identifier)
    for _ in range(10):assert client.get('/api/jobs/'+identifier+'/reader').status_code==200
    assert (root/'soundquill.sqlite3').read_bytes()==before

def test_explicit_state_change_persists_and_source_change_invalidates(analysis):
    app,service,client,ids,_,_,calls,root=analysis
    identifier=ids[0];job=app.lookup(identifier);old=app.project_reads.identity(identifier)
    job['transcript']['segments'][0]['text']='丙项目下周开始。';app.save(job)
    assert app.project_reads.identity(identifier)!=old
    job['state']='failed';app.save(job)
    assert app.lookup(identifier)['state']=='failed' and app.project_reads.identity(identifier) is None
    assert calls==[]

def test_storage_full_is_typed_json_and_other_database_errors_do_not_echo_details(analysis,monkeypatch):
    app,service,client,ids,*_=analysis
    for message,code,status in [('database or disk is full','storage_full',507),('private-database-marker','database_unavailable',503)]:
        monkeypatch.setattr(service,'project',lambda _,text=message:(_ for _ in ()).throw(sqlite3.OperationalError(text)))
        response=client.get('/api/jobs/'+ids[0]+'/reader')
        assert response.status_code==status and response.json()['code']==code
        assert message not in response.text and response.json()['retryable'] is False
