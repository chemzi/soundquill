"""One mutable admission gate; never replace it while old requests are in flight."""
import contextlib,threading,time

class GatePaused(RuntimeError):
    code='rate_limit'
    def __init__(self,seconds):
        self.retry_after_s=seconds
        super().__init__('Provider cooling down; no new HTTP request was sent.')

class RequestGate:
    def __init__(self,limit=4,adaptive=True):
        self.condition=threading.Condition();self.limit=limit;self.effective=limit
        self.adaptive=adaptive;self.active=0;self.waiters=0;self.until=0.;self.successes=0
    def configure(self,limit,adaptive=True):
        if type(limit) is not int or limit not in (1,2,4,8):raise ValueError('并发请选择1、2、4或8。')
        with self.condition:
            if limit!=self.limit or self.adaptive and not adaptive:self.limit=limit;self.effective=limit;self.successes=0
            self.adaptive=adaptive;self.condition.notify_all()
    def snapshot(self):
        with self.condition:
            delay=max(0,self.until-time.monotonic())
            return dict(configured=self.limit,effective=self.effective,active=self.active,waiting=self.waiters,
                cooldownSeconds=round(delay,2),reason='rate_limit' if delay else 'capacity' if self.waiters else None)
    @contextlib.contextmanager
    def lease(self,cancel):
        admitted=False
        with self.condition:self.waiters+=1
        try:
            while True:
                # Authorization callbacks must not run under the gate lock.
                if cancel.is_set():raise InterruptedError()
                with self.condition:
                    delay=self.until-time.monotonic()
                    if delay>0:raise GatePaused(delay)
                    if self.active<self.effective:
                        # The in-flight linearization point, ordered with rate_limit.
                        self.active+=1;admitted=True;self.waiters-=1;break
                    self.condition.wait(.05)
            if cancel.is_set():raise InterruptedError()
            yield
        finally:
            with self.condition:
                if admitted:self.active-=1
                else:self.waiters-=1
                self.condition.notify_all()
    def rate_limit(self,seconds):
        delay=seconds if type(seconds) in (int,float) and 0<=seconds<=3600 else 30
        with self.condition:
            now=time.monotonic()
            if self.adaptive and now>=self.until:self.effective=max(1,self.effective//2)
            self.until=max(self.until,now+delay);self.successes=0;self.condition.notify_all()
    def succeeded(self):
        with self.condition:
            self.successes+=1
            if self.adaptive and self.successes>=8 and time.monotonic()>=self.until:
                self.effective=min(self.limit,self.effective+1);self.successes=0;self.condition.notify_all()

class GatedProvider:
    """Wrap every generate/stream call, including old map/merge and repairs."""
    def __init__(self,provider,gate,authorized=lambda:True):
        self.provider=provider;self.dispatch_gate=gate;self.authorized=authorized
        self.call_timing={};self.on_lifecycle=None
    def notify(self,event):
        if self.on_lifecycle:
            try:self.on_lifecycle(event,dict(self.call_timing))
            except Exception:self.call_timing['observer_failed']=True
    def __getattr__(self,name):return getattr(self.provider,name)
    def _call(self,method,messages,cancel,*args):
        owner=self
        class Cancellation:
            def is_set(self):return cancel.is_set() or not owner.authorized()
        stop=Cancellation();began=time.monotonic();admitted=False
        self.call_timing={'phase':'waiting_gate','gate_wait_started_unix':time.time()}
        try:
            with self.dispatch_gate.lease(stop):
                admitted=True;wait=time.monotonic()-began;started=time.time()
                self.call_timing.update(phase='requesting',gate_wait_seconds=round(wait,6),effective_concurrency=self.dispatch_gate.snapshot()['effective'],provider_started_unix=started)
                self.notify('gate_acquired')
                try:
                    # An observer may perform disk I/O; revocation during it must
                    # still prevent entry to even a non-cooperative provider.
                    if stop.is_set():raise InterruptedError()
                    value=method(messages,stop,*args)
                    if stop.is_set():raise InterruptedError()
                    self.dispatch_gate.succeeded();return value
                except Exception as error:
                    # Mark 429 before releasing the permit; late revoked responses
                    # cannot poison the new configuration's cooldown.
                    if getattr(error,'code',None) in ('rate_limit','rate_limited') and not stop.is_set():self.dispatch_gate.rate_limit(getattr(error,'retry_after_s',None))
                    raise
                finally:
                    self.call_timing.update(phase='provider_ended',provider_finished_unix=time.time())
                    raw=getattr(self.provider,'last_response_diagnostics',None)
                    if isinstance(raw,dict):raw.update(gate_wait_seconds=round(wait,6),effective_concurrency=self.dispatch_gate.snapshot()['effective'],provider_started_unix=started,provider_finished_unix=time.time())
                    self.notify('provider_ended')
        finally:
            if admitted:
                self.call_timing.update(phase='released',gate_released_unix=time.time())
                self.notify('gate_released')
            if not admitted:
                # Never inherit token/HTTP diagnostics from a previous successful call.
                self.provider.last_response_diagnostics={'http_status':None,'transport_end':'not_admitted','gate_wait_seconds':round(time.monotonic()-began,6)}
                self.call_timing.update(phase='not_admitted',gate_wait_seconds=round(time.monotonic()-began,6))
                self.notify('not_admitted')
    def generate(self,messages,cancel):return self._call(self.provider.generate,messages,cancel)
    def generate_stream(self,messages,cancel,on_delta):return self._call(self.provider.generate_stream,messages,cancel,on_delta)

def gated(provider,gate,authorized=lambda:True):
    return provider if isinstance(provider,GatedProvider) and provider.dispatch_gate is gate else GatedProvider(provider,gate,authorized)
