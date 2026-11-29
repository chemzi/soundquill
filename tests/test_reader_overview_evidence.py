"""Actual stage-input whitelist and no-evidence downgrade; local fixtures only."""
import copy
import json
import threading

import pytest
from backend.reader_contract import source_document, validate
from reader_v1_fixture import prompt
from backend.reader_diagnostics import ContractError
from reader_fixture import FixtureProvider, wire_stage, sample
from test_reader_production import make_service, start, wait


def overview_value(source,sid):
    return dict(schema=source['schema'],sourceRevision=source['revision'],**{
        name:dict(text='合成来源的有限概括。',sentenceIds=[sid])
        for name in ('domain','question','about','view','worth')})


def test_overview_only_accepts_sentences_actually_sent_not_full_source_ids():
    source=source_document(sample());unit=source['units'][0]
    reports=[dict(sourceId=unit['id'],sentences=unit['sentences'][:1])]
    wire=json.loads(prompt('overview',source,reports=reports)[-1]['content'])
    assert wire['reports']==[{'sourceId':r['sourceId'],'sentences':[{k:s[k] for k in ('id','text')} for s in r['sentences']]} for r in reports]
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


def test_zero_claims_does_not_block_source_based_overview(tmp_path):
    service,_=make_service(tmp_path)
    class ZeroClaims(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            stage=wire_stage(messages)
            result=super().generate(messages,cancel)
            if stage=='unit_analysis':result['claims']=[]
            return result
    service.analysis.provider_factory=ZeroClaims
    try:
        start(service);doc=wait(service)
        assert doc['status']=='completed'
        assert doc['tasks']['document/overview']['status']=='ready'
        assert sum(stage=='overview' for _,stage in ZeroClaims.calls)==1
        # Legacy evidence builder still refuses empty selected evidence.
        with pytest.raises(ContractError):service.overview_reports(service.source('p'),doc['tasks'])
        calls=ZeroClaims.calls[:];start(service);assert wait(service)['status']=='completed'
        assert ZeroClaims.calls==calls
    finally:service.shutdown()


def test_source_overview_cache_rejects_unknown_id_without_repeating_successes(tmp_path):
    service,_=make_service(tmp_path);FixtureProvider.mode='valid';FixtureProvider.gate=None
    try:
        start(service);assert wait(service)['status']=='completed'
        run=service.runs['p'];unit=run['source']['units'][0]
        cached=run['doc']['tasks']['document/overview']['value']
        # New source-based overview sees all local IDs, but never an unknown ID.
        for name in ('domain','question','about','view','worth'):
            cached[name]['sentenceIds']=['unknown-source-id']
        service.save(run)
        before=len(FixtureProvider.calls);start(service);doc=wait(service)
        assert doc['status']=='completed' and len(FixtureProvider.calls)==before+1
        sent=[unit['sentences'][0]['id']]
        assert doc['tasks']['document/overview']['value']['domain']['sentenceIds']==sent
    finally:service.shutdown()
