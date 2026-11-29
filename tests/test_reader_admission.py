"""429 ordering at the last local send-admission boundary; local providers only."""
import json
import threading
import time

import pytest
from backend import reader_service as module
from backend.providers import AnalysisAPIError
from reader_fixture import FixtureProvider, wire_stage
from test_reader_production import make_service, wait
from test_reader_parallel import run


@pytest.mark.parametrize('repair',[False,True])
def test_429_during_message_preparation_blocks_initial_and_repair_send(tmp_path,monkeypatch,repair):
    service,_=make_service(tmp_path)
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    entered=threading.Event();release=threading.Event();calls=[]
    original_prompt=module.prompt
    def held(stage,*args,**kwargs):
        # errors is the last positional prompt argument. Gate the repair rather
        # than its already admitted first attempt in the second test case.
        if stage=='unit_analysis' and (not repair or args[-1] is not None):
            entered.set();assert release.wait(2)
        return original_prompt(stage,*args,**kwargs)
    monkeypatch.setattr(module,'prompt',held)
    class Local(FixtureProvider):
        mode='valid';gate=None
        def generate(self,messages,cancel):
            stage=wire_stage(messages)
            with service.lock:calls.append((stage,service.runs['p']['rate_limited']))
            if stage=='concise':
                assert entered.wait(2)
                raise AnalysisAPIError('synthetic local 429','rate_limit',True,10,http_status=429)
            if stage=='unit_analysis' and repair:return {'invalid':'local fixture'}
            return super().generate(messages,cancel)
    service.analysis.provider_factory=Local
    try:
        run(service);assert entered.wait(2)
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            with service.lock:
                if service.runs['p']['rate_limited']:break
            time.sleep(.005)
        with service.lock:assert service.runs['p']['rate_limited']
        release.set();doc=wait(service)
        assert doc['status']=='partial'
        assert not any(limited for _,limited in calls)
        assert sum(stage=='unit_analysis' for stage,_ in calls)==int(repair)
        assert len(calls)==1+int(repair)
        outline=next(v for k,v in doc['tasks'].items() if k.endswith('/outline'))
        assert outline['status']=='deferred' and 'value' not in outline
        assert service.runs['p']['admissionSequence']==len(calls)
        assert service.owners['p']==0
    finally:release.set();service.shutdown()
