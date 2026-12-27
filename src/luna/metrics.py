"""One trace per Job. Token counts and decode durations come only from llama-server."""
from contextvars import ContextVar
from dataclasses import dataclass,field
from functools import wraps
from math import isfinite
from time import perf_counter

from .config import public_name

current = ContextVar('response_metrics',default=None)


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
                return fn(*args,**kwargs)
            finally:
                if attribute!='startup' or args[0].process is not previous:
                    setattr(trace,attribute,getattr(trace,attribute)+(perf_counter()-start))
        return measured
    return decorate


@dataclass
class Trace:
    start: float = field(default_factory=perf_counter)
    ttft: float | None = None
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

    def capture(self,frame):
        self.frames.append(dict(session=getattr(frame,'generation',0),source=frame.source,
                                sequence=frame.seq,sampled=frame.sampled,received=frame.received,
                                resolution=frame.resolution,format='PNG'))

    def token(self):
        if self.ttft is None:
            self.ttft = perf_counter()-self.start

    def record(self,model,packet):
        self.calls += 1
        self.model = public_name(model)
        from .config import model_identity
        spec = model_identity(model)
        if spec not in self.models:
            self.models.append(spec)
        timings = packet.get('timings') or {}
        if not isinstance(timings,dict):
            return
        n,ms = timings.get('predicted_n'),timings.get('predicted_ms')
        if type(n) is int and n>1 and type(ms) in (float,int) and isfinite(ms) and ms>0:
            # The first token is produced by prompt evaluation, before decode.
            self.tokens += n-1
            self.generation += ms/1000
            self.measured += 1

    def finish(self,outcome):
        valid = self.measured==self.calls and self.generation>0 and outcome=='ok'
        ids = {name:getattr(self,name) for name in ('task_id','step_id','operation_id') if getattr(self,name)}
        return dict(**ids,frames=self.frames.copy(),request_id=self.request_id,queued=self.queued,first_draw=self.first_draw,total=perf_counter()-self.start,model=self.model,models=self.models.copy(),outcome=outcome,
                    ttft=self.ttft,tools=self.tools,startup=self.startup,calls=self.calls,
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
