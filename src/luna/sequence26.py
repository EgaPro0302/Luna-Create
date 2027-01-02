"""Bounded multi-step requests. Only original clauses can reach an adapter.

No router recursion, generated commands or speculative dispatch to file tools.
An action requiring confirmation suspends the tail in this chat only.
"""
from dataclasses import dataclass
import re
from time import monotonic

from . import goals26
from .intent26 import explain_only,normalize
from .preflight import command
from .trace26 import observe


@dataclass(frozen=True)
class Capability:
    adapter: str
    permission: tuple[str,...]
    resource: str
    requires: str
    evidence: str
    retry: bool = False
    undo: bool = False


TOOLS = {
    'app': Capability('system26',('control',),'application','installed','active window'),
    'window': Capability('system26',('control',),'window','unique window','KWin state'),
    'site': Capability('goals26',('control','network'),'tab','public URL','verified page'),
    'video': Capability('navigator26',('network','browser'),'tab','topic','results'),
    'player': Capability('navigator26',('media',),'media','bound player','media state'),
    'music': Capability('choices26',('media','network'),'media','provider','stream'),
    'files': Capability('files26',('list',),'directory','selected root','search result',True),
}
@dataclass(frozen=True)
class Step:
    kind: str
    clause: str


@dataclass(frozen=True)
class Continuation:
    steps: tuple[Step,...]
    generation: int
    expires: float
    pending: str


JOIN = re.compile(r'(?:,\s*(?:(?:а )?(?:затем|потом|далее|и) )?| (?:а затем|затем|потом|далее|и) )'
                  r'(?=(?:запусти|открой|зайди|перейди|включи|вруби|найди|поищи|сверни|'
                  r'разверни|переключись|сделай|поставь|покажи|мне|нужна?|нужны|нужен|хочу)\b)',re.I)
BLOCK = re.compile(r'\b(?:не|нет|только|без|или|либо|кроме|но|если|когда|пока|стоп|отмена|'
                   r'вместо|удали|отправь|купи|заплати|выполни|установи|измени|опубликуй)\b',re.I)
INDIRECT = re.compile(r'^(?:мне |хочу |нуж(?:на?|ен|ны|но) )',re.I)


def classify(clause):
    from .executive import interpret
    if explain_only(clause):
        return
    q=clause.casefold().strip(' !?.')
    if goals26.target(clause):
        return 'site'
    if INDIRECT.match(q) and goals26.candidate(clause):
        return 'infer'
    from .applications import role
    if re.fullmatch(r'(?:открой|запусти) .+',q) and all(
            role(x) for x in q.split(' ',1)[1].split(' и ')):
        return 'app'
    if re.fullmatch(r'(?:открой|запусти) [\w +()-]+',q):
        plan=interpret(q,[])
        if plan and plan.kind=='launch' and not plan.research:
            return 'app'
    if re.fullmatch(r'(?:сверни|разверни|переключись) [\w -]+',q):
        return 'window'
    if re.fullmatch(r'(?:найди|поищи) (?:мне )?(?:видео|ролик) (?:о |про |на тему )[^,]+',q):
        return 'video'
    if re.fullmatch(r'(?:включи|запусти) (?:первое|первый)(?: видео| ролик)?|'
                    r'(?:сделай|поставь) громкость плеера (?:100|\d{1,2})\s*(?:%|процент\w*)',q):
        return 'player'
    if re.fullmatch(r'(?:включи|вруби) музыку(?: (?:в|через) [\w -]+)?',q):
        return 'music'


def decompose(text):
    if (len(text)>480 or re.search(r'[«»"“”‘’\x27\x60/:;\n]',text) or BLOCK.search(text)
            or not JOIN.search(text)):
        return ()
    parts=JOIN.split(text)
    if not 2<=len(parts)<=5:
        return ()
    steps=[]
    for part in parts:
        clause=normalize(part.strip())
        kind=classify(clause)
        if not kind:
            return ()
        steps.append(Step(kind,clause))
    # Keep the existing atomic application-list semantics.
    if all(s.kind=='app' for s in steps):
        return ()
    return tuple(steps)


def infer_step(e,scope,text,state,cancelled,progress,previous):
    """Ask the selected model for a typed proposal, then re-resolve the subject."""
    from .core import analyze,route
    from .engine import serving
    policy,default=scope[3:5] if len(scope)>=5 else ('',e.model)
    model=route(analyze(text,[],[]),policy,default,e.model)
    if model!=e.model:
        e.stop()
        e.model=model
    if cancelled():
        raise InterruptedError
    e.start(cancelled)
    with serving(e,cancelled) as client:
        proposal=goals26.infer(e,client,text,state,cancelled,progress,previous=previous)
        if proposal is not None:
            return proposal
    e.outcome='waiting'
    return 'Не удалось однозначно определить следующий шаг. Уточни действие и объект.'


def execute(e,text,scope,state,cancelled,progress):
    from . import choices26, navigator26, system26
    from .executive import interpret,execute as launch,Request
    chain=state.pop('sequence',None)
    q=text.casefold().strip(' .!?')
    resume=None
    if chain and q in choices26.YES|choices26.RESUME|choices26.NO:
        if q in choices26.NO or chain.generation!=e.access.generation or monotonic()>chain.expires:
            state.pop(chain.pending,None)
            e.outcome='cancelled'
            return 'План остановлен. Для новых действий нужна новая просьба.'
        expected=choices26.YES if chain.pending in ('offer','proposed_goal') else choices26.RESUME
        if q not in expected or chain.pending not in state:
            state.pop(chain.pending,None)
            e.outcome='waiting'
            return 'Продолжение устарело или ответ не соответствует вопросу. Уточни задачу.'
        steps=chain.steps
        resume={'offer':choices26,'proposed_goal':goals26,'music_wait':choices26,
                'media_wait':navigator26,'visit':navigator26}[chain.pending]
    else:
        steps=decompose(text)
        if not steps:
            return
        for key in ('offer','proposed_goal','choose_site_browser'):
            state.pop(key,None)
    adapters={'system26':system26,'goals26':goals26,'navigator26':navigator26,'choices26':choices26}
    results=[]
    previous=''
    for i,step in enumerate(steps):
        if cancelled():
            raise InterruptedError
        progress('',f'Шаг {i+1} из {len(steps)}')
        if cancelled():
            raise InterruptedError
        e.outcome='ok'
        clause=text if resume else step.clause
        e.command=command(clause,e.request_id)
        if not e.command.text or e.command.missing:
            e.outcome='waiting'
            results.append('Уточни следующий шаг.')
            break
        if step.kind=='infer' and not resume:
            observe('Предложение действия')
            result=infer_step(e,scope,clause,state,cancelled,progress,previous)
        else:
            adapter=resume or adapters[TOOLS[step.kind].adapter]
            observe({system26:'Помощь',goals26:'Сайты и приложения',
                     choices26:'Предпочтения',navigator26:'Браузер и медиа'}[adapter])
            if (not resume and step.kind=='music' and previous=='site'
                    and state.get('last_url')=='https://vk.com/'
                    and re.fullmatch(r'(?:включи|вруби) музыку[.!?]*',clause,re.I)):
                clause='Включи музыку через ВК'
            result=adapter.handle(e,clause,state,cancelled,progress)
            if result is None and not resume and step.kind=='app':
                result=navigator26.handle(e,clause,state,cancelled,progress)
            if result is None and not resume and step.kind=='app':
                plan=interpret(clause,[])
                if plan and plan.kind=='launch':
                    req=Request(e.request_id,state['chat_id'],e.folder,clause,(),e.access.preset)
                    result=launch(e,req,plan,cancelled,progress)[0]
        if cancelled():
            raise InterruptedError
        if result is None:
            e.outcome='unavailable'
            result='Не могу подтвердить этот шаг. Остальные действия остановлены.'
        results.append(result)
        if e.outcome!='ok':
            if e.outcome=='waiting' and i+1<len(steps):
                keys={'infer':('proposed_goal','visit'),'site':('proposed_goal','visit'),
                      'music':('offer','music_wait'),'player':('media_wait','visit'),'video':('visit',)}
                pending=next((k for k in keys.get(step.kind,()) if state.get(k)),None)
                if pending:
                    state['sequence']=Continuation(steps[i:],e.access.generation,monotonic()+90,pending)
            break
        previous=step.kind
        resume=None
    return '\n'.join(results)
