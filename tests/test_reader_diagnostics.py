"""Local fixtures only; no network, no user data, no live settings."""
import copy
import json
import threading
import time

import pytest
from backend.analysis import AnalysisService
from backend.reader_contract import prompt, source_document, validate
from reader_v1_fixture import prompt as v1_prompt
from backend.reader_diagnostics import ContractError, issue
from reader_fixture import FixtureProvider, wire_stage, sample
from test_reader_production import make_service, start, wait


def test_stage_specific_contract_and_no_duplicated_source():
    source=source_document(sample());unit=source['units'][0]
    first=prompt('unit_analysis',source,unit)
    concise=prompt('concise',source,unit)
    block,task=first[-1]['content'].split('</source>',1)
    assert block.splitlines()[1:]==[f"[s{i}] {row['text']}" for i,row in enumerate(unit['sentences'],1)]
    assert 'claims' in task and 'claims' not in concise[-1]['content'].split('</source>',1)[1]
    assert all(name not in first[-1]['content'] for name in ('jsonSchema','sourceRevision','skeletonRevision'))


def test_exact_paths_safe_errors_and_existing_safe_normalization():
    source=source_document(sample());unit=source['units'][0];FixtureProvider.mode='valid'
    sk=validate(FixtureProvider().generate(v1_prompt('outline',source,unit),threading.Event()),'outline',source,unit)
    value=FixtureProvider().generate(v1_prompt('bundle',source,unit,sk),threading.Event())
    value['claims'][0]['sentenceIds']=['secret-private-fabricated-id']
    with pytest.raises(ContractError) as caught:validate(value,'bundle',source,unit,sk)
    assert issue(caught.value)=={'code':'unknown_id','path':'$.claims[0].sentenceIds'}
    assert 'secret' not in str(caught.value)
    value['claims']=[None]
    with pytest.raises(ContractError) as caught:validate(value,'bundle',source,unit,sk)
    assert issue(caught.value)['path']=='$.claims[0]'
    FixtureProvider.mode='format';changes=[]
    value=FixtureProvider().generate(v1_prompt('bundle',source,unit,sk),threading.Event())
    assert validate(value,'bundle',source,unit,sk,normalizations=changes)['claims']
    assert changes==['bom_removed','complete_fence_removed','known_alias']
    FixtureProvider.mode='valid'


def test_repair_trace_survives_success_without_raw_content(tmp_path):
    service,_=make_service(tmp_path)
    class Local(FixtureProvider):
        mode='valid';gate=None;seen={}
        def generate(self,messages,cancel):
            stage=wire_stage(messages)
            self.seen[stage]=self.seen.get(stage,0)+1
            value=super().generate(messages,cancel)
            self.last_response_diagnostics={'usage':{'total_tokens':11,'secret':'do-not-retain'}}
            if stage=='concise' and self.seen[stage]==1:value['text']=None
            if stage=='concise' and self.seen[stage]==2:
                assert '$.text：文字须非空' in messages[-1]['content']
            return value
    service.analysis.provider_factory=Local
    try:
        start(service);doc=wait(service);assert doc['status']=='completed'
        row=next(v for k,v in doc['tasks'].items() if k.endswith('/concise'))
        trace=row['attemptDiagnostics'];assert len(trace)==2
        assert trace[0]['error']=={'code':'invalid_text','path':'$.text','detail':{'maxChars':6000,'chars':-1}}
        assert trace[1]['outcome']=='ready' and row['message']==''
        assert all(t['providerSeconds']>=0 and t['validationSeconds']>=0 for t in trace)
        assert all(t['usage']=={'total_tokens':11} for t in trace)
        assert 'do-not-retain' not in json.dumps(doc)
    finally:service.shutdown()


def configured_analysis(tmp_path):
    a=AnalysisService(lambda:tmp_path,lambda _:None,lambda _:tmp_path,threading.Lock())
    a.configure({'base_url':'https://example.invalid/v1','model':'fixture','api_key':'synthetic-only','allow_text_upload':True})
    return a


def test_connection_observation_ignores_old_completion_and_resets_on_config(tmp_path):
    a=configured_analysis(tmp_path);c=a.configuration()
    begin=lambda:a.begin_external_observation(c['destination_fingerprint'],c['authorization_generation'])
    first=begin();a.finish_external_observation(first,'succeeded')
    assert a.configuration()['external_observation']['state']=='succeeded'
    old=begin();new=begin();a.finish_external_observation(new,'failed');a.finish_external_observation(old,'succeeded')
    assert a.configuration()['external_observation']['state']=='failed'
    pending=begin();a.finish_external_observation(pending,'timeout');a.finish_external_observation(pending,'succeeded')
    assert a.configuration()['external_observation']['state']=='timeout'
    a.configure({'base_url':'https://example.invalid/v1','model':'fixture','allow_text_upload':False})
    a.finish_external_observation(pending,'succeeded')
    assert a.configuration()['external_observation'] is None
    a.configure({'base_url':'https://example.invalid/v1','model':'fixture','allow_text_upload':True})
    assert begin() is None  # captured older generation cannot return
    assert a.configuration()['external_observation'] is None
    a.configure({'base_url':'https://example.invalid/v1','model':'changed','api_key':'synthetic-only','allow_text_upload':True})
    a.finish_external_observation(first,'succeeded')
    assert a.configuration()['external_observation'] is None


def test_reader_reports_success_failure_and_cache_does_not_fake_request(tmp_path):
    service,job=make_service(tmp_path);a=configured_analysis(tmp_path)
    a.project=lambda _:job;a.lookup=lambda _:job;a.folder=lambda _:tmp_path
    class Local(FixtureProvider):
        fingerprint=a.configuration()['destination_fingerprint'];mode='valid';gate=None
    a.provider_factory=Local;service.analysis=a
    def go():
        c=a.configuration();return service.start('p',dict(sourceRevision=service.source('p')['revision'],allow_text_upload=True,destination_fingerprint=c['destination_fingerprint']))
    try:
        go();assert wait(service)['status']=='completed'
        before=copy.deepcopy(a.configuration()['external_observation']);assert before['state']=='succeeded'
        go();assert wait(service)['status']=='completed';assert a.configuration()['external_observation']==before
        job['asr_attempt_id']='next';Local.mode='http-error'
        go();assert wait(service)['status']=='partial';assert a.configuration()['external_observation']['state']=='failed'
    finally:service.shutdown()


def test_timeout_during_validation_cannot_be_overwritten_by_late_ready(tmp_path,monkeypatch):
    from backend import reader_service as module
    original=module.validate_unit_analysis;entered=threading.Event();release=threading.Event()
    def held(*args,**kwargs):
        entered.set();assert release.wait(2)
        return original(*args,**kwargs)
    monkeypatch.setattr(module,'validate_unit_analysis',held)
    FixtureProvider.mode='valid';FixtureProvider.gate=None
    service,_=make_service(tmp_path)
    try:
        start(service);assert entered.wait(1)
        end=time.monotonic()+1
        while time.monotonic()<end:
            doc=service.get('p')['analysis']
            row=next(v for k,v in doc['tasks'].items() if k.endswith('/outline'))
            if row['status']=='timeout':break
            time.sleep(.01)
        assert row['status']=='timeout'
        release.set();doc=wait(service)
        row=next(v for k,v in doc['tasks'].items() if k.endswith('/outline'))
        assert row['status']=='timeout' and 'value' not in row
    finally:release.set();service.shutdown()
