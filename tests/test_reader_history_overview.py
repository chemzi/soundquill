"""History GET validates overview evidence without writes, requests or layer loss."""
import copy
import pytest
from backend.reader_service import ReaderService
from reader_fixture import FixtureProvider
from test_reader_production import make_service,start,wait


def completed(tmp_path):
    FixtureProvider.mode='valid';FixtureProvider.gate=None;FixtureProvider.calls=[]
    service,_=make_service(tmp_path);start(service)
    assert wait(service)['status']=='completed'
    run=service.runs['p'];unit=run['source']['units'][0]
    # Deliberately reconstruct the legacy dependency contract, not a new source-based task.
    run['doc'].pop('pipelineVersion',None)
    used=run['doc']['tasks'][unit['id']+'/bundle']['value']['claims'][0]['sentenceIds']
    for field in ('domain','question','about','view','worth'):
        run['doc']['tasks']['document/overview']['value'][field]['sentenceIds']=used[:]
    return service,run,unit


@pytest.mark.parametrize('reopen',[False,True])
def test_get_downgrades_only_bad_overview_and_never_mutates_history(tmp_path,reopen):
    service,run,unit=completed(tmp_path)
    cached=run['doc']['tasks']['document/overview']['value']
    used=run['doc']['tasks'][unit['id']+'/bundle']['value']['claims'][0]['sentenceIds']
    unused=next(s['id'] for s in unit['sentences'] if s['id'] not in used)
    for field in ('domain','question','about','view','worth'):cached[field]['sentenceIds']=[unused]
    service.save(run);raw=copy.deepcopy(run['doc']);path=service.path('p')
    before=path.read_bytes();mtime=path.stat().st_mtime_ns;calls=len(FixtureProvider.calls)
    reader=ReaderService(service.analysis) if reopen else service
    try:
        for _ in range(2):
            opened=reader.get('p')['analysis'];overview=opened['tasks']['document/overview']
            assert opened['status']=='partial' and overview['status']=='invalid'
            assert overview['issues']==[{'code':'unknown_id','path':'$.domain.sentenceIds'}]
            assert 'value' not in overview and overview['readValidation']=='local-evidence-v1'
            assert {k:v for k,v in opened['tasks'].items() if k!='document/overview'}=={k:v for k,v in raw['tasks'].items() if k!='document/overview'}
            assert len(FixtureProvider.calls)==calls
            assert path.read_bytes()==before and path.stat().st_mtime_ns==mtime
            assert run['doc']==raw
    finally:
        if reopen:reader.shutdown()
        service.shutdown()


@pytest.mark.parametrize('variant',['normal','old_prompt','valid_changed_citation','no_overview'])
def test_valid_old_history_is_preserved_exactly_without_regeneration(tmp_path,variant):
    service,run,unit=completed(tmp_path)
    if variant=='old_prompt':run['doc']['promptVersion']='reader-20261024-1'
    if variant=='valid_changed_citation':
        sid=unit['sentences'][0]['id']
        run['doc']['tasks'][unit['id']+'/bundle']['value']['claims'][0]['sentenceIds']=[sid]
        for field in ('domain','question','about','view','worth'):
            run['doc']['tasks']['document/overview']['value'][field]['sentenceIds']=[sid]
    if variant=='no_overview':
        run['doc']['tasks'].pop('document/overview');run['doc']['status']='partial'
    service.save(run);expected=copy.deepcopy(run['doc']);before=service.path('p').read_bytes()
    calls=len(FixtureProvider.calls);service.shutdown();reader=ReaderService(service.analysis)
    try:
        assert reader.get('p')['analysis']==expected
        assert reader.path('p').read_bytes()==before
        assert len(FixtureProvider.calls)==calls
    finally:reader.shutdown()


def test_unverified_dependency_cannot_authorize_overview_citations(tmp_path):
    service,run,unit=completed(tmp_path)
    run['doc']['tasks'][unit['id']+'/bundle']['value']['claims'][0]['parentId']='foreign-parent'
    service.save(run);before=service.path('p').read_bytes();calls=len(FixtureProvider.calls)
    try:
        overview=service.get('p')['analysis']['tasks']['document/overview']
        assert overview['status']=='invalid' and overview['issues'][0]['code']=='parent_mismatch'
        assert 'value' not in overview
        assert service.path('p').read_bytes()==before and len(FixtureProvider.calls)==calls
    finally:service.shutdown()
