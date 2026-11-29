import json,threading,time
from concurrent.futures import ThreadPoolExecutor
import pytest
from backend.request_gate import RequestGate,gated,GatePaused
from backend.providers import AnalysisAPIError
from backend.text_import import parse_source
from reader_fixture import FixtureProvider, wire_stage
from test_reader_production import make_service,wait

def experiment(folder,cap,limited=False):
    folder.mkdir(parents=True,exist_ok=True);service,job=make_service(folder)
    job['transcript']=parse_source({'format':'plain','text':('甲'*3400+'。\n\n')*4})
    config={**service.analysis.configuration(),'request_timeout_seconds':5,'reader_concurrency':cap,'adaptive_concurrency':True}
    service.analysis.configuration=lambda:dict(config)
    events=[];guard=threading.Lock();origin=time.monotonic();ready=[];limited_at=[]
    admitted=threading.Event()
    class Local(FixtureProvider):
        mode='valid';gate=None;calls=[];current=0;peak=0;requests=0
        def generate(self,messages,cancel):
            stage=wire_stage(messages)
            with guard:
                Local.current+=1;Local.requests+=1;n=Local.requests;Local.peak=max(Local.peak,Local.current)
                events.append(dict(stage=stage,request=n,event='start',at=time.monotonic()-origin))
                if n==cap:admitted.set()
            try:
                assert admitted.wait(3), 'initial request slots must fill'
                if limited and n==1:
                    limited_at.append(time.monotonic()-origin)
                    raise AnalysisAPIError('local synthetic 429','rate_limit',True,10,http_status=429)
                time.sleep(.15)
                return super().generate(messages,cancel)
            finally:
                with guard:events.append(dict(stage=stage,request=n,event='end',at=time.monotonic()-origin));Local.current-=1
    service.analysis.provider_factory=Local;emit=service.emit
    def tracked(run,keys,status,**fields):
        result=emit(run,keys,status,**fields)
        if result and status=='ready':
            ready.extend(dict(stage=key.split('/')[-1],at=time.monotonic()-origin) for key in keys)
        return result
    service.emit=tracked
    try:
        service.start('p',dict(sourceRevision=service.source('p')['revision'],allow_text_upload=True,destination_fingerprint=config['destination_fingerprint'],concurrency=cap))
        doc=wait(service)
        if limited:
            assert doc['status']=='partial' and Local.requests==cap
            assert all(e['at']<=limited_at[0] for e in events if e['event']=='start')
            assert service.analysis.request_gate.snapshot()['effective']==max(1,cap//2)
        else:
            assert doc['status']=='completed' and Local.requests==2*len(service.source('p')['units'])+1
            assert Local.peak==cap
        return dict(cap=cap,limited=limited,actualPeak=Local.peak,calls=Local.requests,totalSeconds=time.monotonic()-origin,
            firstReadableSeconds=min((x['at'] for x in ready if x['stage']!='outline'),default=None),events=events,ready=ready,dispatch=service.analysis.request_gate.snapshot(),status=doc['status'])
    finally:service.shutdown()

@pytest.mark.parametrize('cap',[2,4,8])
def test_real_reader_scheduler_cap_delay_and_429(cap,tmp_path):
    experiment(tmp_path/'normal',cap);experiment(tmp_path/'limited',cap,True)

def test_dynamic_downshift_keeps_old_inflight_count_and_never_replaces_gate():
    gate=RequestGate(8);release=threading.Event();all_entered=threading.Event();entered=[];cancel=threading.Event()
    def owner(i):
        with gate.lease(cancel):
            entered.append(i)
            if len(entered)==8:all_entered.set()
            assert release.wait(2)
    with ThreadPoolExecutor(9) as pool:
        old=[pool.submit(owner,i) for i in range(8)];assert all_entered.wait(1)
        gate.configure(2);assert gate.snapshot()['active']==8 and gate.snapshot()['effective']==2
        new=pool.submit(owner,9);time.sleep(.03);assert len(entered)==8
        release.set()
        for future in old:future.result()
        new.result()
    assert gate.snapshot()['active']==0

def test_noncooperative_cancel_holds_permit_until_generate_exits():
    gate=RequestGate(1);entered=threading.Event();release=threading.Event();cancel=threading.Event()
    class Local:
        def generate(self,messages,stop):entered.set();assert release.wait(2);return {'late':True}
    provider=gated(Local(),gate)
    with ThreadPoolExecutor(1) as pool:
        result=pool.submit(provider.generate,[],cancel);assert entered.wait(1);cancel.set()
        assert gate.snapshot()['active']==1
        release.set()
        with pytest.raises(InterruptedError):result.result()
    assert gate.snapshot()['active']==0

def test_shared_cooldown_blocks_another_provider_and_repair_without_http():
    gate=RequestGate(4);calls=[];cancel=threading.Event()
    class Local:
        def generate(self,messages,stop):calls.append(1);raise AnalysisAPIError('synthetic','rate_limit',True,10,http_status=429)
    first=gated(Local(),gate);other=gated(Local(),gate)
    with pytest.raises(AnalysisAPIError):first.generate([],cancel)
    with pytest.raises(GatePaused):other.generate([],cancel)
    with pytest.raises(GatePaused):first.generate([],cancel)  # format-repair entry shares the same gate
    assert len(calls)==1 and gate.snapshot()['active']==0 and gate.snapshot()['effective']==2

def test_disabling_adaptive_restores_manual_limit_but_keeps_cooldown():
    gate=RequestGate(8);gate.rate_limit(10);gate.configure(8,False)
    value=gate.snapshot()
    assert value['effective']==8 and value['cooldownSeconds']>0
    with pytest.raises(GatePaused):
        with gate.lease(threading.Event()):pytest.fail('cooldown must remain')

def test_legacy_explicit_single_slot_choice_is_preserved():
    from backend.reader_policy import preferences
    assert preferences({'reader_concurrency':1})['reader_concurrency']==1
    assert preferences({'reader_concurrency':2})['reader_concurrency']==4
