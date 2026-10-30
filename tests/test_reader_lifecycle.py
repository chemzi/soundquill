import json,threading,time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import pytest
from backend.reader_diagnostics import safe_timing
from backend.request_gate import gated,RequestGate
from reader_fixture import FixtureProvider
from test_reader_production import make_service,start,wait

def records(folder):
    return [json.loads(line) for path in (folder/'reader-diagnostics').glob('*.jsonl') for line in path.read_text(encoding='utf-8').splitlines()]

@pytest.mark.parametrize('cancel',[False,True])
def test_timeout_cancel_records_true_provider_exit_and_gate_release_without_early_release(tmp_path,cancel):
    service,_=make_service(tmp_path);entered=threading.Event();release=threading.Event()
    class Held(FixtureProvider):
        mode='valid';gate=None
        def generate(self,messages,stop):
            entered.set();assert release.wait(3)
            return super().generate(messages,threading.Event())
    service.analysis.provider_factory=Held
    try:
        start(service);assert entered.wait(1)
        if cancel:service.cancel('p')
        else:
            end=time.monotonic()+2
            while time.monotonic()<end and not any(t['status']=='timeout' for t in service.get('p')['analysis']['tasks'].values()):time.sleep(.005)
        assert service.analysis.request_gate.snapshot()['active']>0
        timed_out={k for k,t in service.get('p')['analysis']['tasks'].items() if t['status']=='timeout'}
        before=records(tmp_path);assert any(r['event']=='gate_acquired' for r in before)
        assert not any(r['event']=='gate_released' for r in before)
        release.set();doc=wait(service);assert service.analysis.request_gate.snapshot()['active']==0
        audit=records(tmp_path);assert any(r['event']=='gate_released' for r in audit)
        for t in doc['tasks'].values():
            for row in t.get('attemptDiagnostics',[]):
                timing=row['providerTiming']
                assert timing['gate_released_unix']>=timing['provider_finished_unix']>=timing['provider_started_unix']
        if cancel:assert not any(t['status']=='ready' for t in doc['tasks'].values())
        else:assert timed_out and all(doc['tasks'][key]['status']=='timeout' and 'value' not in doc['tasks'][key] for key in timed_out)
    finally:release.set();service.shutdown()

def test_gate_queue_timeout_is_not_reported_as_a_sent_model_request(tmp_path):
    service,_=make_service(tmp_path)
    try:
        with ExitStack() as occupied:
            occupied.enter_context(service.analysis.request_gate.lease(threading.Event()))
            # The fixture gate's initial effective capacity is two.
            occupied.enter_context(service.analysis.request_gate.lease(threading.Event()))
            start(service)
            end=time.monotonic()+2
            while time.monotonic()<end and service.owners.get('p',0):time.sleep(.005)
            doc=service.get('p')['analysis']
            timed=[t for t in doc['tasks'].values() if t['status']=='timeout']
            assert timed and all(t['code']=='queue_timeout' for t in timed)
            assert all('provider_started_unix' not in a['providerTiming'] for t in timed for a in t['attemptDiagnostics'])
        doc=wait(service)
        blocked=[t for t in doc['tasks'].values() if t['status']=='blocked']
        assert blocked and all(t['requestSent'] is False for t in blocked)
    finally:service.shutdown()

def test_diagnostic_whitelist_excludes_private_text_nonfinite_numbers_and_unknown_fields():
    class Local:
        last_response_diagnostics={'transport_end':'PRIVATE-MARKER','answer':'PRIVATE-MARKER','received_bytes':99,'first_content_seconds':float('nan'),'http_status':200}
        call_timing={'phase':'requesting','provider_started_unix':10,'secret':'PRIVATE-MARKER'}
    assert safe_timing(Local())=={'provider_started_unix':10,'http_status':200,'received_bytes':99,'phase':'requesting'}

def test_failed_checkpoint_keeps_saved_results_and_stops_without_new_provider_calls(tmp_path,monkeypatch):
    import errno
    import backend.reader_service as module
    service,_=make_service(tmp_path);FixtureProvider.mode='valid';FixtureProvider.gate=None;FixtureProvider.calls=[]
    try:
        start(service);assert wait(service)['status']=='completed'
        before=(tmp_path/'reader-v1.json').read_bytes();count=len(FixtureProvider.calls)
        monkeypatch.setattr(module,'atomic_json',lambda *args:(_ for _ in ()).throw(OSError(errno.ENOSPC,'synthetic full disk')))
        with pytest.raises(OSError):start(service)
        assert len(FixtureProvider.calls)==count and (tmp_path/'reader-v1.json').read_bytes()==before
        assert service.runs['p']['cancel'].is_set() and service.runs['p']['doc']['persistenceError']=='storage_unavailable'
    finally:service.shutdown()

def test_revocation_during_gate_observer_prevents_noncooperative_provider_entry():
    gate=RequestGate(1);entered=threading.Event();release=threading.Event();cancel=threading.Event();calls=[]
    class Local:
        def generate(self,messages,stop):calls.append(1);return {}
    provider=gated(Local(),gate)
    def observe(event,timing):
        if event=='gate_acquired':entered.set();assert release.wait(2)
    provider.on_lifecycle=observe
    with ThreadPoolExecutor(1) as pool:
        result=pool.submit(provider.generate,[],cancel);assert entered.wait(1);cancel.set();release.set()
        with pytest.raises(InterruptedError):result.result()
    assert calls==[] and gate.snapshot()['active']==0
