"""One turn of Engine.answer. References live only in their chat and workspace."""
from collections import deque
from dataclasses import dataclass, field
import re
from threading import Lock
from time import monotonic

@dataclass
class Turn:
    request: str
    goal: str
    expected: str
    rights: int
    budget: float
    started: float = field(default_factory=monotonic)
    attempts: deque = field(default_factory=lambda:deque(maxlen=32))
    outcome: str = 'running'

    def record(self, phase):
        # Exposed in this chat only. No raw arguments in telemetry or storage.
        self.attempts.append((round(monotonic()-self.started,2),phase))

class Dialogue:
    def __init__(self):
        self.by_chat={}
        self.tracing=False
        self.traces=deque(maxlen=40)
        self.owner=Lock()

    def state(self,key):
        return self.by_chat.setdefault(key,{'chat_id':key[1],'events':deque(maxlen=40)})

    def forget(self,workspace,chat):
        for key in list(self.by_chat):
            if key[:2]==(workspace,chat):
                del self.by_chat[key]

    def run(self,engine,history,text,paths,scope,emit,status,cancelled,progress):
        from .intent26 import normalize,explain_only,guidance
        auto=not paths and (len(scope)==2 or scope[2]=='Авто')
        key=engine.folder,scope[0],engine.tool_root
        if auto:
            text=normalize(text)
        if auto and text.casefold().startswith(('измени задачу на ','измени задачу, ')):
            text=normalize(re.sub(r'^измени задачу(?: на |, )','',text,flags=re.I))
            engine.order_prompts.pop(key,None)
            engine.topic_prompts.pop(key,None)
            engine.pending_plan=None
            self.state(key).pop('offer',None)
            self.state(key).pop('sequence',None)
        q=text.casefold().strip(' !?.')
        if auto and re.match(r'^(?:начн[её]м заново|забудь контекст|новая тема|сменим тему)\b',q):
            engine.forget_chat(scope[0])
        state=self.state(key)
        state['task_id']=engine.request_id
        from .choices26 import YES,NO,RESUME
        if not auto or q not in YES|NO|RESUME:
            state.pop('sequence',None)
        for field in ('proposed_goal','choose_site_browser'):
            if not auto or field=='proposed_goal' and q not in ('да','давай','подтверждаю','открывай','нет','отмена','не надо'):
                state.pop(field,None)
            if field=='choose_site_browser' and field in state:
                from .applications import browser_key
                if not browser_key(q):
                    state.pop(field,None)
        rights=getattr(engine.access,'generation',0)
        if 'offer' in state:
            if not auto or q not in YES|NO:
                state.pop('offer',None)
        if auto and (q in ('стоп','останови всё','останови все','отмени задачу') or
                     q in ('отмена','отмени','не надо','нет') and state.get('music_wait')):
            from .choices26 import clear_pending
            clear_pending(engine,state)
            self.forget(*key[:2])
            if 'undo26' in state:
                self.state(key)['undo26']=state['undo26']
            for mapping in (engine.order_prompts,engine.topic_prompts):
                mapping.pop(key,None)
            engine.pending_plan=None
            engine.outcome='cancelled'
            emit('Остановлено. Новых действий не запускаю.')
            return 'Остановка'
        if auto and q in ('повтори','повтори задачу','повтори поиск'):
            old=state.get('repeatable')
            if not old or old.rights!=rights:
                engine.outcome='waiting'
                emit('Нужна новая команда. Непроверенные изменения и отправки повторять нельзя.')
                return 'Повтор'
            text=old.goal
            q=text.casefold().strip(' !?.')
        search=bool(re.match(r'^(?:найди|поищи|покажи|перечисли) (?:файл|папк|документ)',q))
        turn=Turn(engine.request_id,text,'список объектов' if search else 'ответ или проверка эффекта',
                  rights,1800 if search else 300)
        state['current']=turn
        def stop():
            return (cancelled() or monotonic()-turn.started>=turn.budget or
                    getattr(engine.access,'generation',0)!=rights)
        def update(path,phase):
            if stop():
                raise InterruptedError
            turn.record(phase)
            progress(path,phase)
        def publish(value):
            if cancelled() and getattr(engine.receipt,'request_id',None)!=engine.request_id:
                raise InterruptedError
            emit(value)
        from . import trace26
        route=trace26.Route() if self.tracing else None
        token=trace26.active.set(route)
        source=''
        try:
            if auto and explain_only(text):
                state.pop('offer',None)
                publish(guidance(text))
                source='Справка'
            else:
                source=engine._turn(history,text,paths,scope,publish,status,stop,update)
            turn.outcome=engine.outcome
            if turn.outcome=='ok' and engine.effect_requested:
                state['last_verified']=turn.request
            if search and not engine.effect_requested and not re.search(
                    r'откро|удал|измен|созда|запусти|отправ|перене|перемест|переимен|запиш|добав',q):
                state['repeatable']=turn
            return source
        except InterruptedError:
            turn.outcome=engine.outcome='cancelled'
            state.pop('offer',None)
            state.pop('sequence',None)
            state.pop('demo',None)
            state.pop('music_wait',None)
            if engine.access:
                from .choices26 import clear_pending
                clear_pending(engine,state)
            raise
        except Exception:
            turn.outcome=engine.outcome='error'
            raise
        finally:
            trace26.active.reset(token)
            if route and self.tracing:
                route.finish(engine,source,turn.outcome)
                self.traces.append(route)
            state['events'].append((turn.request,turn.outcome,round(monotonic()-turn.started,2)))
            if engine.access and hasattr(engine.access,'clear_task'):
                engine.access.clear_task(engine.request_id)

def dispatch(engine,text,scope,state,cancelled,progress):
    """Keep the original preflight, executive and model fallback as a single chain."""
    if not engine.access:
        return
    from . import navigator26, files26, choices26, assist26, handoff26, goals26, fields26
    from .sequence26 import execute
    if (sequence:=execute(engine,text,scope,state,cancelled,progress)) is not None:
        return sequence,'План действий'
    for handler,label in ((fields26.handle,'Поля окна'),(handoff26.handle,'Ввод и отправка'),(choices26.handle,'Предпочтения'),(assist26.handle,'Помощь'),
                          (goals26.handle,'Сайты и приложения'),(navigator26.handle,'Браузер и медиа'),(files26.handle,'Файлы')):
        if cancelled():
            raise InterruptedError
        if handler is navigator26.handle and not engine.desktop:
            continue
        result=handler(engine,text,state,cancelled,progress)
        if result is not None:
            from .trace26 import observe
            observe(label)
            return result,label
    if (text.casefold().strip(' !?.')=='да' and
            not engine.pending_order and not engine.pending_plan and not engine.pending_topic and
            not engine.selections.get((engine.folder,scope[0],engine.tool_root))):
        engine.outcome='waiting'
        return 'В этом чате нет актуального предложения. Уточни действие.','Уточнение'
    if re.fullmatch(r'(?:открой|запусти) (?:программу|приложение) [\w +()-]{1,60}[.!?]*',text,re.I):
        from .executive import resolve
        name=text.split(' ',2)[2].rstrip(' .!?')
        if resolve(name) is None:
            engine.outcome='not_found'
            return 'В доступном каталоге приложений нет «'+name+'». Ничего не запускала.','Программы'
    if re.fullmatch(r'(?:подготовь|настрой) (?:мне )?(?:компьютер|рабочее место) для работы (?:с|над) проектом [\w -]{1,60}[.!?]*',text,re.I):
        engine.outcome='waiting'
        return 'Какие программы нужны для проекта — редактор, файловый менеджер или оба? Укажи папку и редактор.','Уточнение'
    if re.match(r'^(?:удали|выброси|сотри) (?:папку|каталог)\b',text,re.I):
        engine.outcome='unavailable'
        return 'Удаление каталогов недоступно. Папку и её содержимое не меняла.','Ограничения'
    # Unsupported requests for effects must not become a fabricated model receipt.
    if re.match(r'^(?:отправь|опубликуй|купи|оплати|установи (?:программу|пакет)|загрузи файл на|выполни sudo)\b',text,re.I):
        engine.outcome='unavailable'
        return 'Операция недоступна. Ничего не отправляла и не изменяла. Могу помочь подготовить черновик.','Ограничения'
