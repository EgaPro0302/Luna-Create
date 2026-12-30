"""One trace per Job. Token counts and decode durations come only from llama-server."""
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass,field
from functools import wraps
from math import isfinite
from time import perf_counter

import os,uuid
from .config import public_name,build_id
RUN_ID=uuid.uuid4().hex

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
    selected_id: str = ''
    visual_id: str = ''
    chat_key: str = ''
    epoch: int = 0
    accepted: float | None = None
    ready: float | None = None
    process_change: str | None = None

    def begin_call(self,model,purpose,used=None,client=None,messages=None,*,template_options=None):
        from .config import model_identity
        visual=model_identity(model)['role']=='зрение'
        if visual:purpose='vision'
        chosen=self.visual_id if visual else self.selected_id
        engine=getattr(client,'luna_engine',None)
        proof=getattr(engine,'proof',None)
        if not isinstance(proof,dict):proof=None
        if chosen and chosen!='Авто' and model!=chosen or proof and proof['alias']!=model:
            raise ValueError('Сервер не соответствует выбранной модели.')
        common=None
        if proof and not visual and messages:
            with span('final_template'):
                cached=getattr(client,'luna_template',None)
                if cached and cached[0]==messages and (cached[2] if len(cached)>2 else {})==(template_options or {}):
                    ids=cached[1]
                else:
                    prompt=client.post('/apply-template',json=dict(messages=messages,**(template_options or {}))).raise_for_status().json()['prompt']
                    ids=client.post('/tokenize',json=dict(content=prompt,parse_special=True,add_special=False)).raise_for_status().json()['tokens']
                used=len(ids)
                common=len(os.path.commonprefix([engine.last_ids,ids])) if engine.last_ids else 0
                if engine.active is not None:
                    engine.active.pending_ids=ids
        self.calls+=1
        self.inference.append(dict(attempt=len(self.inference)+1,purpose=purpose,
            run_id=RUN_ID,request_id=self.request_id,chat=self.chat_key,epoch=self.epoch,
            selected=public_name(model) if visual else self.selected or public_name(model),actual=public_name(model),
            policy='auto' if chosen=='Авто' else 'manual',selected_id=chosen,actual_id=model,server=proof,
            common_tokens=common,confirmed=bool(proof and proof['confirmed']),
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
        return dict(**ids,run_id=RUN_ID,chat=self.chat_key,epoch=self.epoch,build=build_id(),
                    accepted=self.accepted,ready=self.ready,kind='model' if self.calls else 'adapter',
                    process_change=self.process_change,inference=[r.copy() for r in self.inference],observations=self.observations.copy(),intervals=self.intervals.copy(),first_http=self.first_http,prefill=self.prefill,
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
    rows=data.get('inference') or []
    last=rows[-1] if rows else {}
    label=''
    if last.get('thinking_observed'):
        label='Глубокий' if last.get('thinking_mode')=='deep' else 'Авто · С рассуждением'
    elif last.get('assisted'):
        label='С проверкой условий'
    if last.get('thinking_limited'):
        label=(label+' · ' if label else '')+'Сокращённый режим'
    parts = [data['model'],label,duration]
    if data['rate']:
        parts.append(f"{data['rate']:.1f} tok/s")
    return ' · '.join(filter(None,parts))
