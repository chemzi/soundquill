"""Actual stage-input whitelist and no-evidence downgrade; local fixtures only."""
import copy
import json
import threading

import pytest
from backend.reader_contract import source_document, prompt, validate
from backend.reader_diagnostics import ContractError
from reader_fixture import FixtureProvider, sample
from test_reader_production import make_service, start, wait


def overview_value(source,sid):
    return dict(schema=source['schema'],sourceRevision=source['revision'],**{
        name:dict(text='合成来源的有限概括。',sentenceIds=[sid])
        for name in ('domain','question','about','view','worth')})


def test_overview_only_accepts_sentences_actually_sent_not_full_source_ids():
    source=source_document(sample());unit=source['units'][0]
    reports=[dict(sourceId=unit['id'],sentences=unit['sentences'][:1])]
    wire=json.loads(prompt('overview',source,reports=reports)[-1]['content'])
    assert wire['reports']==reports
    assert validate(overview_value(source,unit['sentences'][0]['id']),'overview',source,reports=reports)
    with pytest.raises(ContractError) as caught:
        validate(overview_value(source,unit['sentences'][1]['id']),'overview',source,reports=reports)
    assert (caught.value.code,caught.value.path)==('unknown_id','$.domain.sentenceIds')


@pytest.mark.parametrize('reports_kind',['missing','empty','empty_sentences','changed_text','foreign_id','foreign_unit'])
def test_overview_fails_closed_without_valid_supplied_local_evidence(reports_kind):
    source=source_document(sample());unit=source['units'][0]
    reports=[dict(sourceId=unit['id'],sentences=copy.deepcopy(unit['sentences'][:1]))]
    if reports_kind=='missing':reports=None
    elif reports_kind=='empty':reports=[]
    elif reports_kind=='empty_sentences':reports[0]['sentences']=[]
    elif reports_kind=='changed_text':reports[0]['sentences'][0]['text']='invented'
    elif reports_kind=='foreign_id':reports[0]['sentences'][0]['id']='unknown'
    else:reports[0]['sourceId']='unknown'
    with pytest.raises(ContractError):validate(overview_value(source,unit['sentences'][0]['id']),'overview',source,reports=reports)


def test_zero_claims_preserves_other_layers_and_never_calls_or_retries_overview(tmp_path):
    service,_=make_service(tmp_path)
    class ZeroClaims(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            stage=json.loads(messages[-1]['content'])['stage']
            assert stage!='overview','no-evidence overview must not call a provider'
            result=super().generate(messages,cancel)
            if stage=='outline':result['claims']=[]
            return result
    service.analysis.provider_factory=ZeroClaims
    try:
        start(service);doc=wait(service)
        assert doc['status']=='partial'
        assert doc['tasks']['document/overview']['status']=='blocked'
        assert doc['tasks']['document/overview']['code']=='missing_overview_evidence'
        assert all(row['status']=='ready' for key,row in doc['tasks'].items() if key!='document/overview')
        calls=ZeroClaims.calls[:];start(service);again=wait(service)
        assert again['status']=='partial' and ZeroClaims.calls==calls
        assert not any(stage=='overview' for _,stage in calls)
    finally:service.shutdown()


def test_overview_cache_is_revalidated_against_actual_report_subset(tmp_path):
    service,_=make_service(tmp_path);FixtureProvider.mode='valid';FixtureProvider.gate=None
    try:
        start(service);assert wait(service)['status']=='completed'
        run=service.runs['p'];unit=run['source']['units'][0]
        cached=run['doc']['tasks']['document/overview']['value']
        # This ID exists locally but was not supplied by the actual bundle claims.
        for name in ('domain','question','about','view','worth'):
            cached[name]['sentenceIds']=[unit['sentences'][0]['id']]
        service.save(run)
        before=len(FixtureProvider.calls);start(service);doc=wait(service)
        assert doc['status']=='completed' and len(FixtureProvider.calls)==before+1
        sent=doc['tasks'][unit['id']+'/bundle']['value']['claims'][0]['sentenceIds']
        assert doc['tasks']['document/overview']['value']['domain']['sentenceIds']==sent
    finally:service.shutdown()
