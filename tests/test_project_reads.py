"""Synthetic SQLite only. No live data, network, or engine startup."""
import copy,json,sqlite3,threading
from pathlib import Path
import pytest
from contextlib import ExitStack
import time
from fastapi import HTTPException
from backend.project_reads import ProjectReads
from backend import project_reads as module
from test_reader_production import make_service,start,wait

def store(tmp_path, live=True):
    service,job=make_service(tmp_path)
    job['transcript']['synthetic_metadata']='x'*2000000
    jobs={'p':job} if live else {}
    connection=sqlite3.connect(tmp_path/'soundquill.sqlite3')
    connection.executescript('CREATE TABLE jobs(id TEXT PRIMARY KEY,metadata TEXT);CREATE TABLE deleted_file_records(id TEXT PRIMARY KEY);')
    connection.execute('INSERT INTO jobs VALUES (?,?)',('p',json.dumps(job)));connection.commit();connection.close()
    reads=ProjectReads(lambda:tmp_path,jobs,threading.RLock(),lambda value:value.copy())
    return reads,jobs,job,service

@pytest.mark.parametrize('live',[True,False])
def test_repeated_read_identity_and_source_projection_do_no_writes_or_rehash(tmp_path,monkeypatch,live):
    reads,jobs,job,service=store(tmp_path,live);calls=[];original=module.digest
    monkeypatch.setattr(module,'digest',lambda value:(calls.append(1),original(value))[1])
    service.analysis.project=reads.lookup;service.analysis.lookup=reads.lookup;service.analysis.source_identity=reads.identity
    try:
        before=(tmp_path/'soundquill.sqlite3').read_bytes();source=service.source('p');token=reads.identity('p')
        reads.connection.set_authorizer(lambda action,*args:sqlite3.SQLITE_DENY if action in {sqlite3.SQLITE_INSERT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE,sqlite3.SQLITE_CREATE_TABLE} else sqlite3.SQLITE_OK)
        for _ in range(100):
            assert reads.identity('p')==token and service.source('p') is source
        assert len(calls)==1 and (tmp_path/'soundquill.sqlite3').read_bytes()==before
    finally:service.shutdown();reads.close()

@pytest.mark.parametrize('live',[True,False])
def test_equal_length_source_change_and_tombstone_invalidate_read_cache(tmp_path,live):
    reads,jobs,job,service=store(tmp_path,live)
    try:
        old=reads.identity('p')
        changed=copy.deepcopy(job);text=changed['transcript']['segments'][0]['text'];changed['transcript']['segments'][0]['text']='替'+text[1:]
        if live:jobs['p']['transcript']=changed['transcript'];reads.published(jobs['p'])
        else:
            with sqlite3.connect(tmp_path/'soundquill.sqlite3') as con:con.execute('UPDATE jobs SET metadata=? WHERE id=?',(json.dumps(changed),'p'))
        assert reads.identity('p')!=old
        with sqlite3.connect(tmp_path/'soundquill.sqlite3') as con:con.execute('INSERT INTO deleted_file_records VALUES (?)',('p',))
        with pytest.raises(HTTPException) as caught:reads.identity('p')
        assert caught.value.status_code==404
    finally:service.shutdown();reads.close()

def test_published_in_place_change_attempt_state_and_missing_segments_are_checked(tmp_path):
    reads,jobs,job,service=store(tmp_path)
    try:
        old=reads.identity('p');job['transcript']['segments'][0]['text']='同长度的新来源。';reads.published(job)
        assert reads.identity('p')!=old
        old=reads.identity('p');job['asr_attempt_id']='next';assert reads.identity('p')!=old
        job['state']='running';assert reads.identity('p') is None
        job['state']='completed';job['transcript']={'segments':[]};assert reads.identity('p') is None
    finally:service.shutdown();reads.close()

def test_reader_uses_current_light_identity_and_cancels_when_source_published(tmp_path,monkeypatch):
    reads,jobs,job,service=store(tmp_path)
    service.analysis.project=reads.lookup;service.analysis.lookup=reads.lookup;service.analysis.source_identity=reads.identity
    from reader_fixture import FixtureProvider
    release=threading.Event();FixtureProvider.mode='valid';FixtureProvider.gate=release
    try:
        start(service);run=service.runs['p']
        import backend.reader_service as reader
        original=reader.digest
        monkeypatch.setattr(reader,'digest',lambda value:(_ for _ in ()).throw(AssertionError('hot eligibility must not hash source')))
        for _ in range(100):assert service.eligible(run)
        job['transcript']['segments'][0]['text']='来源已修改';reads.published(job)
        assert not service.eligible(run) and run['doc']['stopReason']=='source_changed'
        release.set();wait(service)
        # A GET must hide an old-source document; its cancelled historical file is preserved.
        doc=json.loads((tmp_path/'reader-v1.json').read_text(encoding='utf-8'));assert doc['status']=='cancelled'
    finally:release.set();FixtureProvider.gate=None;service.shutdown();reads.close()

@pytest.mark.parametrize('change',['delete','replace','attempt','state'])
def test_change_while_gate_queued_prevents_send_and_does_not_recreate_deleted_record(tmp_path,change):
    reads,jobs,job,service=store(tmp_path)
    service.analysis.project=reads.lookup;service.analysis.lookup=reads.lookup;service.analysis.source_identity=reads.identity
    from reader_fixture import FixtureProvider
    FixtureProvider.mode='valid';FixtureProvider.gate=None;FixtureProvider.calls=[]
    try:
        with ExitStack() as held:
            held.enter_context(service.analysis.request_gate.lease(threading.Event()))
            held.enter_context(service.analysis.request_gate.lease(threading.Event()))
            start(service)
            if change=='delete':
                with sqlite3.connect(tmp_path/'soundquill.sqlite3') as con:
                    con.execute('INSERT INTO deleted_file_records VALUES (?)',('p',));con.execute('DELETE FROM jobs WHERE id=?',('p',))
            elif change=='replace':
                new=copy.deepcopy(job['transcript']);text=new['segments'][0]['text'];new['segments'][0]['text']='替'+text[1:];job['transcript']=new
            elif change=='attempt':job['asr_attempt_id']='new-attempt'
            else:job['state']='running'
        end=time.monotonic()+3
        while time.monotonic()<end and service.owners.get('p',0):time.sleep(.005)
        assert not service.owners.get('p',0) and FixtureProvider.calls==[]
        assert service.runs['p']['doc']['status']=='cancelled'
        if change=='delete':
            with sqlite3.connect(tmp_path/'soundquill.sqlite3') as con:assert con.execute('SELECT count(*) FROM jobs').fetchone()[0]==0
    finally:service.shutdown();reads.close()
