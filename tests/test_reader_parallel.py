"""Real ReaderService DAG, fixed local providers; no online calls or private data."""
import copy
import json
import threading
import time

import pytest
from fastapi import HTTPException
from backend.reader_contract import prompt, validate_concise, validate, PIPELINE_VERSION
from backend.reader_service import ReaderService
from backend.providers import AnalysisAPIError
from reader_fixture import FixtureProvider, wire_stage
from test_reader_production import make_service, wait


def run(service, concurrency=2):
    return service.start('p',dict(sourceRevision=service.source('p')['revision'],
        allow_text_upload=True,destination_fingerprint='synthetic-destination',concurrency=concurrency))


def timeline_run(folder,concurrency):
    folder.mkdir(parents=True,exist_ok=True)
    service,_=make_service(folder)
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    origin=time.monotonic();events=[];event_lock=threading.Lock()
    def event(stage,action):
        with event_lock:events.append(dict(stage=stage,event=action,seconds=round(time.monotonic()-origin,6)))
    class Timed(FixtureProvider):
        mode='valid';gate=None;calls=[];live=0;peak=0
        def generate(self,messages,cancel):
            stage=wire_stage(messages);event(stage,'request_start')
            time.sleep({'concise':.15,'unit_analysis':.30,'overview':.20}[stage])
            value=super().generate(messages,cancel);event(stage,'provider_end');return value
    service.analysis.provider_factory=Timed
    emit=service.emit
    def logged(run,keys,status,**fields):
        published=emit(run,keys,status,**fields)
        if published and status=='ready':
            for key in keys:event(key.split('/')[-1],'ready')
        return published
    service.emit=logged
    try:
        run(service,concurrency);doc=wait(service)
        assert doc['status']=='completed'
        starts={e['stage']:e['seconds'] for e in events if e['event']=='request_start'}
        ends={e['stage']:e['seconds'] for e in events if e['event']=='provider_end'}
        ready={e['stage']:e['seconds'] for e in events if e['event']=='ready'}
        assert len(starts)==3 and len(Timed.calls)==3
        assert ready['bundle']>=ready['outline']>=ends['unit_analysis']
        if concurrency==2:
            assert starts['unit_analysis']<ends['concise'] and starts['concise']<ends['unit_analysis']
            assert starts['overview']<ends['unit_analysis']  # not gated by skeleton or bundle
            assert ready['concise']<ready['outline']
        else:
            ordered=sorted(starts,key=starts.get)
            assert all(starts[b]>=ends[a] for a,b in zip(ordered,ordered[1:]))
        return dict(concurrency=concurrency,sourceReadableSeconds=0,
            firstGeneratedReadableSeconds=min(ready[k] for k in ('concise','bundle','overview')),
            totalSeconds=max(ready.values()),readySeconds=ready,events=events,
            sourceRevision=doc['sourceRevision'],pipelineVersion=doc['pipelineVersion'],calls=len(starts))
    finally:service.shutdown()


def test_actual_provider_intervals_overlap_and_total_time_falls(tmp_path):
    serial=timeline_run(tmp_path/'serial',1);parallel=timeline_run(tmp_path/'parallel',2)
    assert parallel['totalSeconds']<serial['totalSeconds']*.8


def test_independent_concise_contract_preserves_local_identity_and_conditions(tmp_path):
    service,_=make_service(tmp_path);source=service.source('p');unit=source['units'][0]
    messages=prompt('concise',source,unit)
    wire=messages[-1]['content']
    assert 'skeleton' not in wire and 'sourceRevision' not in wire
    assert wire.split('</source>',1)[0].splitlines()[1:]==[
        f"[s{i}] {row['text']}" for i,row in enumerate(unit['sentences'],1)]
    FixtureProvider.mode='valid';FixtureProvider.gate=None
    value=FixtureProvider().generate(messages,threading.Event())
    value=validate_concise(value,source,unit)
    assert value['conditionIds'] and value['inputBasis']=='source-v1'
    for field,bad in [('conditionIds',['foreign']),('sourceId','foreign'),('speakerId','invented'),('inputBasis','legacy')]:
        corrupted={**value,field:bad}
        with pytest.raises(ValueError):validate(corrupted,'concise',source,unit,source_basis=True)
    service.shutdown()


def test_unit_analysis_failure_keeps_independent_results_for_explicit_retry(tmp_path):
    service,_=make_service(tmp_path)
    class BadAnalysis(FixtureProvider):
        mode='valid';gate=None;calls=[];broken=True
        def generate(self,messages,cancel):
            value=super().generate(messages,cancel)
            if wire_stage(messages)=='unit_analysis' and self.broken:return {'invalid':True}
            return value
    service.analysis.provider_factory=BadAnalysis
    try:
        run(service);doc=wait(service);uid=service.source('p')['units'][0]['id']
        assert doc['status']=='partial'
        assert doc['tasks'][uid+'/outline']['status']=='invalid'
        assert doc['tasks'][uid+'/bundle']['status']=='invalid'
        assert doc['tasks'][uid+'/concise']['status']=='ready'
        assert doc['tasks']['document/overview']['status']=='ready'
        before=BadAnalysis.calls[:];BadAnalysis.broken=False
        run(service);assert wait(service)['status']=='completed'
        assert [stage for _,stage in BadAnalysis.calls[len(before):]]==['unit_analysis']
    finally:service.shutdown()


def test_rate_limit_defers_unsent_branches_without_auto_retry(tmp_path):
    service,_=make_service(tmp_path)
    class Limited(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            super().generate(messages,cancel)
            raise AnalysisAPIError('synthetic local 429','rate_limit',True,10,http_status=429)
    service.analysis.provider_factory=Limited
    try:
        run(service,1);doc=wait(service)
        assert len(Limited.calls)==1 and doc['status']=='partial'
        assert sum(t['status']=='deferred' for t in doc['tasks'].values())==3
        assert all(t.get('code')=='rate_limited' for t in doc['tasks'].values())
        with pytest.raises(HTTPException) as caught:run(service)
        assert caught.value.status_code==429 and len(Limited.calls)==1
    finally:service.shutdown()


def test_new_overview_history_uses_all_and_only_original_sentences_without_requests(tmp_path):
    service,_=make_service(tmp_path);FixtureProvider.mode='valid';FixtureProvider.gate=None;FixtureProvider.calls=[]
    try:
        run(service);doc=wait(service);active=service.runs['p'];u=active['source']['units'][0]
        assert doc['pipelineVersion']==PIPELINE_VERSION
        # Valid sentence not selected by bundle remains real input to the new overview branch.
        assert doc['tasks']['document/overview']['value']['domain']['sentenceIds']==[u['sentences'][0]['id']]
        before=service.path('p').read_bytes();calls=len(FixtureProvider.calls)
        reopened=ReaderService(service.analysis)
        try:assert reopened.get('p')['analysis']==doc
        finally:reopened.shutdown()
        assert service.path('p').read_bytes()==before and len(FixtureProvider.calls)==calls
        active['doc']['tasks']['document/overview']['value']['domain']['sentenceIds']=['foreign']
        service.save(active);bad=service.path('p').read_bytes()
        assert service.get('p')['analysis']['tasks']['document/overview']['status']=='invalid'
        assert service.path('p').read_bytes()==bad and len(FixtureProvider.calls)==calls
    finally:service.shutdown()


@pytest.mark.parametrize('cap',[1,2])
def test_multiple_source_units_keep_global_provider_cap(cap,tmp_path):
    from backend.text_import import parse_source
    service,job=make_service(tmp_path)
    job['transcript']=parse_source({'format':'plain','text':('😀来源句。仅在条件满足时适用。'*400)})
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    class Concurrent(FixtureProvider):
        mode='valid';gate=None;calls=[];active_requests=0;maximum=0;guard=threading.Lock()
        def generate(self,messages,cancel):
            with self.guard:
                type(self).active_requests+=1;type(self).maximum=max(self.maximum,self.active_requests)
            try:
                time.sleep(.03);return super().generate(messages,cancel)
            finally:
                with self.guard:type(self).active_requests-=1
    service.analysis.provider_factory=Concurrent
    try:
        count=len(service.source('p')['units']);assert count>=2
        run(service,cap);doc=wait(service)
        assert doc['status']=='completed' and Concurrent.maximum==cap
        assert len(Concurrent.calls)==2*count+1
    finally:service.shutdown()


def test_cancelled_noncooperative_requests_hold_slots_and_never_publish_to_new_batch(tmp_path):
    service,_=make_service(tmp_path)
    entered=threading.Event();release=threading.Event()
    class Held(FixtureProvider):
        mode='valid';gate=None;calls=[];arrivals=0;guard=threading.Lock()
        def generate(self,messages,cancel):
            with self.guard:
                type(self).arrivals+=1
                if self.arrivals==2:entered.set()
            assert release.wait(3)
            return super().generate(messages,cancel)
    service.analysis.provider_factory=Held
    try:
        first=run(service);assert entered.wait(1)
        service.cancel('p');second=run(service);assert first['batchId']!=second['batchId']
        time.sleep(.05);assert Held.arrivals==2  # new requests cannot steal occupied slots
        service.cancel('p');release.set();doc=wait(service)
        assert doc['batchId']==second['batchId'] and doc['status']=='cancelled'
        assert Held.arrivals==2 and not any(t.get('value') for t in doc['tasks'].values())
        assert json.loads(service.path('p').read_text(encoding='utf-8'))==doc
    finally:release.set();service.shutdown()


def test_late_rate_limit_from_revoked_generation_cannot_cool_down_new_authorization(tmp_path):
    service,_=make_service(tmp_path);entered=threading.Event();release=threading.Event()
    config={**service.analysis.configuration(),'authorization_generation':1,'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    class LateLimit(FixtureProvider):
        mode='valid';gate=None
        def generate(self,messages,cancel):
            entered.set();assert release.wait(2)
            raise AnalysisAPIError('synthetic late 429','rate_limit',True,10,http_status=429)
    service.analysis.provider_factory=LateLimit
    try:
        run(service,1);assert entered.wait(1)
        config['authorization_generation']=3;release.set()
        assert wait(service)['status']=='cancelled'
        assert not service.cooldowns
    finally:release.set();service.shutdown()


@pytest.mark.parametrize('value',[0,3,True,'2',None])
def test_concurrency_validation_does_not_send(value,tmp_path):
    service,_=make_service(tmp_path)
    try:
        with pytest.raises(HTTPException):run(service,value)
        assert not service.runs
    finally:service.shutdown()
