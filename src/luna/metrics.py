"""One trace per Job. Token counts and decode durations come only from llama-server."""
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass,field
from functools import wraps
from math import isfinite
from time import perf_counter

from .config import public_name

current = ContextVar('response_metrics',default=None)


@contextmanager
def span(stage):
    """Intervals relative to Enter may overlap. Never add nested durations."""
    trace=current.get()
    if trace is None:
        yield
        return
    start=perf_counter()-trace.start
    try:
        yield
    finally:
        if len(trace.intervals)<128:
            trace.intervals.append((stage,start,perf_counter()-trace.start))


def timed(attribute):
    def decorate(fn):
        @wraps(fn)
        def measured(*args,**kwargs):
            trace = current.get()
            if trace is None:
                return fn(*args,**kwargs)
            previous = args[0].process if attribute=='startup' else None
            start = perf_counter()
            try:
                with span(attribute):
                    return fn(*args,**kwargs)
            finally:
                if attribute=='startup':
                    trace.process_change=('reused' if previous is args[0].process and previous else
                                          'changed' if previous else 'started' if args[0].process else None)
                if attribute!='startup' or args[0].process is not previous:
                    setattr(trace,attribute,getattr(trace,attribute)+(perf_counter()-start))
        return measured
    return decorate


@dataclass
class Trace:
    start: float = field(default_factory=perf_counter)
    ttft: float | None = None
    observations: list = field(default_factory=list)
    intervals: list = field(default_factory=list)
    first_http: float | None = None
    prefill: float | None = None
    first_paint: float | None = None
    last_paint: float | None = None
    cancel_at: float | None = None
    queued: float | None = None
    first_draw: float | None = None
    request_id: str = ''
    startup: float = 0
    tools: float = 0
    generation: float = 0
    tokens: int = 0
    calls: int = 0
    measured: int = 0
    task_id: str = ''
    step_id: str = ''
    operation_id: str = ''
    model: str = ''
    models: list = field(default_factory=list)
    frames: list = field(default_factory=list)
    route: str = ''
    operations: list = field(default_factory=list)

    inference: list = field(default_factory=list)
    selected: str = ''
    process_change: str | None = None

    def begin_call(self,model,purpose,used=None):
        self.calls+=1
        self.inference.append(dict(attempt=len(self.inference)+1,purpose=purpose,
            selected=self.selected or public_name(model),actual=public_name(model),
            template_tokens=used,start=perf_counter()-self.start,state='running'))

    def event(self,key):
        if self.inference:
            self.inference[-1].setdefault(key,perf_counter()-self.start)

    def capture(self,frame):
        self.frames.append(dict(session=getattr(frame,'generation',0),source=frame.source,
                                sequence=frame.seq,sampled=frame.sampled,received=frame.received,
                                resolution=frame.resolution,format='PNG'))

    def token(self):
        if self.ttft is None:
            self.ttft = perf_counter()-self.start

    def record(self,model,packet):
        if not self.inference or self.inference[-1]['state']!='running':
            self.calls += 1
        self.model = public_name(model)
        from .config import model_identity
        spec = model_identity(model)
        if spec not in self.models:
            self.models.append(spec)
        timings = packet.get('timings') or {}
        if not isinstance(timings,dict):
            return
        if self.inference and self.inference[-1]['state']=='running':
            row=self.inference[-1]
            row.update({k:v for k,v in timings.items() if k in
                ('prompt_n','cache_n','prompt_ms','predicted_n','predicted_ms')
                and type(v) in (float,int) and isfinite(v)})
            if row['template_tokens'] is None:
                usage=packet.get('usage') or {}
                if isinstance(usage,dict) and type(usage.get('prompt_tokens')) is int:
                    row['template_tokens']=usage['prompt_tokens']
            row.update(end=perf_counter()-self.start,state='complete')
        prompt=timings.get('prompt_ms')
        if type(prompt) in (float,int) and isfinite(prompt) and prompt>=0:
            self.prefill=(self.prefill or 0)+prompt/1000
        n,ms = timings.get('predicted_n'),timings.get('predicted_ms')
        if type(n) is int and n>1 and type(ms) in (float,int) and isfinite(ms) and ms>0:
            # The first token is produced by prompt evaluation, before decode.
            self.tokens += n-1
            self.generation += ms/1000
            self.measured += 1

    def finish(self,outcome):
        valid = self.measured==self.calls and self.generation>0 and outcome=='ok'
        ids = {name:getattr(self,name) for name in ('task_id','step_id','operation_id') if getattr(self,name)}
        for row in self.inference:
            if row['state']=='running':
                row.update(state=outcome,end=perf_counter()-self.start)
        return dict(**ids,process_change=self.process_change,inference=[r.copy() for r in self.inference],observations=self.observations.copy(),intervals=self.intervals.copy(),first_http=self.first_http,prefill=self.prefill,
                    first_paint=self.first_paint,last_paint=self.last_paint,cancel_at=self.cancel_at,
                    frames=self.frames.copy(),request_id=self.request_id,queued=self.queued,first_draw=self.first_draw,total=perf_counter()-self.start,model=self.model,models=self.models.copy(),outcome=outcome,
                    ttft=self.ttft,tools=self.tools,startup=self.startup or None,calls=self.calls,
                    generation=self.generation if valid else None,
                    decode_tokens=self.tokens if valid else None,
                    rate=self.tokens/self.generation if valid else None)


def caption(data):
    seconds = data['total']
    m,s = divmod(int(seconds),60)
    duration = f'{m}m {s:02}s' if m else f'{seconds:.1f}s' if seconds>=.05 else '<0.1s'
    parts = [data['model'],duration]
    if data['rate']:
        parts.append(f"{data['rate']:.1f} tok/s")
    return ' · '.join(filter(None,parts))
