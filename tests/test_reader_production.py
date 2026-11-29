import copy,json,threading,time
from types import SimpleNamespace
import pytest
from backend.reader_contract import source_document,validate
from reader_v1_fixture import prompt
from backend.reader_service import ReaderService
from reader_fixture import FixtureProvider,sample

def fixture_result(stage,source,u,sk=None):return FixtureProvider().generate(prompt(stage,source,u,sk),threading.Event())
def test_source_unicode_duplicates_null_time_and_attempt_identity():
    s=source_document(sample(),'attempt-a');u=s['units'][0]
    assert u['start'] is None and u['end'] is None
    for row in u['sentences']:assert u['full'][row['start']:row['end']]==row['text']
    assert len({x['id'] for x in u['sentences']})==len(u['sentences'])
    assert source_document(sample(),'attempt-b')['revision']!=s['revision']
    assert u['full'].startswith('😀') and u['sentences'][0]['end']==len('😀相同原句。')

@pytest.mark.parametrize('mode',['valid','format','bad','null'])
def test_real_contract_variants_and_foreign_refs(mode):
    FixtureProvider.mode='valid';s=source_document(sample());u=s['units'][0];sk=validate(fixture_result('outline',s,u),'outline',s,u)
    FixtureProvider.mode=mode;v=fixture_result('bundle',s,u,sk)
    if mode in ('bad','null'):
        with pytest.raises(ValueError):validate(v,'bundle',s,u,sk)
    else:
        got=validate(v,'bundle',s,u,sk);assert len(got['excerptSentenceIds'])==3
        got['excerptSentenceIds']=got['excerptSentenceIds'][:1];got['roles']=[]
        got['claims'][0]['sentenceIds']=[u['sentences'][1]['id']]
        assert validate(got,'bundle',s,u,sk)['roles']==[]
        got['claims'][0]['id']=u['topicId']+':invented'
        with pytest.raises(ValueError):validate(got,'bundle',s,u,sk)
    FixtureProvider.mode='valid'

def make_service(tmp_path):
    job=dict(id='p',state='completed',transcript=sample(),asr_attempt_id='a')
    analysis=SimpleNamespace(project=lambda _:job,lookup=lambda _:job,folder=lambda _:tmp_path,provider_factory=FixtureProvider,
      configuration=lambda:dict(configured=True,text_upload_approved=True,destination_fingerprint='synthetic-destination',model='fixture',request_timeout_seconds=.15))
    return ReaderService(analysis),job
def start(service):return service.start('p',dict(sourceRevision=service.source('p')['revision'],allow_text_upload=True,destination_fingerprint='synthetic-destination'))
def wait(service):
    end=time.monotonic()+5
    # Match the worker's locked unit -> overview ownership handoff; an unlocked
    # observation can see its transient decrement before the next increment.
    def pending():
        with service.lock:return service.owners.get('p',0)
    while time.monotonic()<end and pending():time.sleep(.01)
    assert not pending()
    return service.get('p')['analysis']
def test_persist_reopen_cache_without_provider_and_failed_local_retry(tmp_path):
    FixtureProvider.calls=[];FixtureProvider.gate=None;FixtureProvider.mode='bad'
    service,job=make_service(tmp_path);start(service);doc=wait(service)
    assert doc['tasks'][service.source('p')['units'][0]['id']+'/bundle']['status']=='invalid'
    assert sum(stage=='unit_analysis' for _,stage in FixtureProvider.calls)==2
    concise_calls=sum(stage=='concise' for _,stage in FixtureProvider.calls)
    FixtureProvider.mode='valid';start(service);doc=wait(service)
    assert doc['status']=='completed'
    assert sum(stage=='concise' for _,stage in FixtureProvider.calls)==concise_calls
    another,_=make_service(tmp_path);before=len(FixtureProvider.calls)
    assert another.get('p')['analysis']['status']=='completed' and len(FixtureProvider.calls)==before
    start(service);assert wait(service)['status']=='completed'
    service.shutdown();another.shutdown()
def test_timeout_cancel_late_never_publish_or_release_slot_early(tmp_path):
    FixtureProvider.gate=threading.Event();FixtureProvider.calls=[];FixtureProvider.mode='valid'
    service,job=make_service(tmp_path);first=start(service)
    key=service.source('p')['units'][0]['id']+'/outline';deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        doc=service.get('p')['analysis']
        if doc['tasks'][key]['status']=='timeout':break
        time.sleep(.02)
    assert doc['tasks'][key]['status']=='timeout' and service.owners['p']>0
    service.cancel('p');second=start(service);assert second['batchId']!=first['batchId']
    service.cancel('p');FixtureProvider.gate.set();doc=wait(service)
    assert doc['status']=='cancelled' and not any(t['status']=='ready' for t in doc['tasks'].values())
    FixtureProvider.gate=None;service.shutdown()
def test_overlapping_srt_keeps_original_times_and_cross_segment_ids():
    from backend.text_import import parse_source
    transcript=parse_source({'format':'srt','text':'1\n00:00:00,000 --> 00:00:03,000\n😀第一段。\n\n2\n00:00:01,000 --> 00:00:04,000\n第二段条件。'})
    u=source_document(transcript)['units'][0]
    assert [s['segmentId'] for s in u['sentences']]==['seg000001','seg000002']
    assert [s['timeStart'] for s in u['sentences']]==[0,1]
