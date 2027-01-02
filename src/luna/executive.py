"""Luna Core. Only the current user's unquoted input may authorize an action."""
from .metrics import span
from dataclasses import dataclass
import re
from time import monotonic

from .config import public_name
from .task_state import Checkpoint, SUCCESS, UNKNOWN, FAILURE


@dataclass(frozen=True)
class Request:
    request_id: str
    chat: int
    workspace: object
    text: str
    attachments: tuple
    policy: str


@dataclass(frozen=True)
class Plan:
    kind: str
    targets: tuple = ()
    both: bool = False
    research: int = 0


from .applications import normalize, browser_key

ALIASES = {
    'code': ('vs code','вс код','ви эс код','ви эс code','vs код','всcode',
             'visual studio code','визуал студио код','вижуал студио код','мы сщву'),
    'firefox': ('fire fox','фаре фокс','фаер фокс','файр фокс','фаирфокс','fireфокс','фаер fox','лису','ашкуащч'),
    'kcalc': ('калькулятор','kcalc','кей кальк'),
    'dolphin': ('долфин','дельфин','dolphin'),
    'konsole': ('консоль','konsole'),
    'telegram': ('telegram','телеграм','телеграмм'),
    'discord': ('discord','дискорд'),
    'kate': ('кейт','kate'),
}


def resolve(name):
    key = normalize(name)
    from .catalog import entries
    if browser:=browser_key(name):
        from .applications import installed,flatpak_browser
        if not installed(browser) and (item:=flatpak_browser(browser)):
            return 'desktop:'+item.path.stem
        if browser!='google-chrome':
            return browser
    if browser=='google-chrome':
        return 'desktop:google-chrome' if 'google-chrome' in entries() else 'google-chrome'
    if key==normalize('браузер'):
        from .applications import default_browser
        return default_browser() or '?'
    alias = next((app for app,aliases in ALIASES.items() if key in map(normalize,aliases)),None)
    if alias in ('code','firefox','kate','dolphin','kcalc'):
        return alias
    if key in ('code','код','браузер','браузерслисой'):
        return
    catalog=entries()
    matches = [ident for ident,item in catalog.items()
               if any(normalize(alias or name)==normalize(n) for n in item.names)]
    matches = [ident for ident in matches if getattr(catalog[ident],'trusted',False)] or matches
    if len(matches)==1:
        return 'desktop:'+matches[0]
    if matches or alias:
        return '?'


ORDINALS = ('первый','второй','третий','четвертый','пятый')
SEARCH_STEP = re.compile(
    r'(?:,? (?:а затем|затем|далее|потом|и) |, )(?:в (?:браузере|интернете) )?'
    r'(?:найди|поищи) (?:(?:пять|5) )?(?:источники|источников|сайты|сайтов|страницы|страниц)'
    r'(?: по теме)?(?:,? (?:и|затем|потом) )открой (\w+)(?:-й)?(?: источник| результат| сайт)?$')
CONDITION = re.compile(r',? (?:только )?если (?:есть (?:оба|обе|все)|(?:оба|обе|все) (?:есть|установлены|доступны))$')


def interpret(text,history):
    q = ' '.join(text.casefold().replace('ё','е').split()).strip(' .!?')
    q = re.sub(r'^(?:(?:луна?|luna|привет)[!,]? )+', '',q)
    q = re.sub(r'^(?:пожалуйста|мне нужен (?:браузер|редактор)|мне нужна программа),? ', '',q)
    q = re.sub(r'^(можно|можешь) мне (открыть|запустить) ',r'\1 \2 ',q)
    if q in ('как тебя зовут','кто ты','как твое имя','назови себя','ты кто'):
        return Plan('identity')
    if re.fullmatch(r'(?:а )?(?:конкретнее,? )?(?:какая (?:ты |у тебя |именно |твоя )?модель|какая модель (?:активна|загружена)|назови свою модель)',q):
        return Plan('model')
    if q in ('а какая именно','а конкретнее','конкретнее','какая именно'):
        prior = history[-1] if history else ()
        return Plan('model' if len(prior)>2 and prior[0]=='assistant' and 'Личность' in prior[2] else 'subject')
    if q in ('назови техническое название весов','какие веса загружены','техническое название модели'):
        return Plan('weights')
    if q in ('как это сделать','как показать рабочий стол'):
        return Plan('how')
    if re.fullmatch(r'(?:не делай этого|не (?:запускай|открывай) .+|стоп|останови все)',q):
        return Plan('stop')
    if re.fullmatch(r'(?:покажи|перейди на|альтабнись на|(?:нажми )?(?:alt|альт)[ + -]*(?:tab|таб) на) (?:мой )?рабочий стол',q):
        return Plan('show')
    q = re.sub(r'(?:,? пожалуйста,?)(?= |$)','',q).strip()
    q = re.sub(r'^можно мне (открыть|запустить) ',r'можно \1 ',q)
    m = re.fullmatch(r'(?:(?:открой|запусти|open|launch|(?:можешь|можно) (?:открыть|запустить)) (?:мне )?(?:приложение )?(.+)|(.+) (?:открой|запусти))',q)
    if not m:
        return
    body = m[1] or m[2]
    research=0
    if step:=SEARCH_STEP.search(body):
        rank=step[1]
        if rank in ORDINALS:
            research=ORDINALS.index(rank)+1
        elif rank in ('1','2','3','4','5'):
            research=int(rank)
        else:
            return Plan('unclear')
        body=body[:step.start()]
    both=bool(CONDITION.search(body))
    body=CONDITION.sub('',body)
    if re.search(r'[./:"«»“”]|^(?:файл|(?:мой )?проект|папку|сайт|ссылку|документ) ',body):
        return
    if re.search(r'\b(?:ой|нет|только если|кроме|или|либо)\b',body):
        return Plan('unclear')
    if (' и ' in body and not all(any(normalize(part) in map(normalize,variants) for variants in ALIASES.values())
                                     for part in body.split(' и ')) and (exact:=resolve(body)) and exact!='?'):
        return Plan('launch',(exact,),both,research)
    parts = re.split(r'(?:,? (?:и|затем|потом|and) |, )(?:открой |запусти )?',body)
    targets = []
    for part in parts:
        if part.startswith(('не запускай ','не открывай ')):
            return Plan('unclear')
        app = resolve(part)
        if app=='?':
            return Plan('unclear')
        if not app:
            if len(parts)>1 or part in ('код','code') or (q.startswith('запусти ') and part!='браузер'):
                return Plan('unclear')
            return
        if app not in targets:
            targets.append(app)
    return Plan('launch',tuple(targets),both,research) if targets else Plan('unclear')


def execute(engine,req,plan,cancelled,progress):
    kind = plan.kind
    if kind=='identity':
        return 'Я Luna.', 'Личность'
    if kind in ('model','weights','help','capture_status','diagnostic'):
        from .capabilities import describe
        return describe(engine,kind), 'Личность' if kind in ('model','weights') else 'Справка'
    if kind=='subject':
        return 'Что именно уточнить?', 'Уточнение'
    if kind=='how':
        return 'Для показа рабочего стола в KDE используй сочетание Meta+D. Alt+Tab переключает окна.', 'Справка'
    if kind=='stop':
        return 'Новых действий не выполняю.', 'Остановка'
    if kind=='unclear':
        return 'Уточни название приложения. Ничего не запускала.', 'Уточнение'
    if not engine.access or not engine.desktop or engine.access.preset in ('deny','read'):
        raise ValueError('Управление запрещено в настройках доступа.')
    from .applications import installed,ProfileRequired
    from .catalog import entries,verified
    if plan.both and len(plan.targets)<2:
        engine.outcome='waiting'
        return 'Укажи оба приложения. Запуск отменён.', 'Уточнение'
    if plan.both and not all(verified(entries().get(t[8:])) if t.startswith('desktop:') else installed(t)
                             for t in plan.targets):
        engine.outcome='unavailable'
        return 'Доступны не все приложения. Запуск отменён.', 'Программы'
    state = Checkpoint(engine,req.chat,'astra')
    if state.data.get('status')!='acknowledged' and any(
            step['effect'] and step['outcome']==UNKNOWN for step in state.data.get('steps',())):
        engine.outcome='unknown'
        return 'Предыдущий эффект не подтверждён. Сначала скажи «Проверь запуск».', 'Проверка запуска'
    command=getattr(engine,'command',None)
    state.start(kind,request=req.request_id,targets=plan.targets,root=str(engine.tool_root),research=plan.research,
                both=plan.both,forbidden=getattr(command,'forbidden',()),corrected=bool(getattr(command,'correction','')))
    results = []
    controller = engine.desktop.controller
    engine.screen_scope = (engine.folder,req.chat,engine.tool_root)
    for target in plan.targets or ('desktop',):
        if cancelled():
            state.save('cancelled')
            raise InterruptedError
        progress('',f'{len(results)+1} / {len(plan.targets) or 1} · {target}')
        if cancelled():
            state.save('cancelled')
            raise InterruptedError
        if not engine.access or engine.access.preset in ('deny','read'):
            state.save('partial' if results else 'denied',reason='access')
            engine.outcome='partial' if results else 'unavailable'
            results.append('Доступ отозван. Остальные приложения не запускала.')
            break
        state.begin(kind,True,app=target)
        start = monotonic()
        try:
            if kind=='show':
                with controller.action('Показ рабочего стола',cancelled) as check:
                    check()
                    engine.desktop.windows.show_desktop(True)
                    if not engine.desktop.windows.show_desktop():
                        raise ValueError('KWin не подтвердил показ рабочего стола.')
                    message = 'Рабочий стол показан.'
            else:
                message = controller.launch(target,cancelled)
                if target=='code':
                    message = message.replace('· code','· VS Code')
            outcome = SUCCESS
        except InterruptedError:
            state.save('cancelled')
            raise
        except ProfileRequired as exc:
            state.finish(UNKNOWN,'waiting',elapsed=round(monotonic()-start,4))
            engine.outcome='waiting'
            results.append(str(exc))
            if len(results)<len(plan.targets):
                results.append('Остальные программы не запускала.')
            break
        except (ValueError,OSError) as exc:
            message = target+' · '+(str(exc) if isinstance(exc,ValueError) else 'Ошибка запуска')
            outcome = FAILURE if re.search('не разрешено|запрещено|не установлено|несколько окон',message) else UNKNOWN
        state.finish(outcome,'running',elapsed=round(monotonic()-start,4))
        results.append(message)
        if outcome!=SUCCESS and len(plan.targets)==1 and not plan.research:
            state.save('failed')
            raise ValueError(message)
        if outcome!=SUCCESS and (plan.both or 'не разрешено' in message):
            break
    if state.data['status']=='running':
        complete = all(step['outcome']==SUCCESS for step in state.data['steps'])
        unknown=any(step['outcome']==UNKNOWN for step in state.data['steps'])
        engine.outcome='unknown' if unknown else 'waiting' if plan.research else 'ok' if complete else 'partial'
        state.save('done' if engine.outcome=='ok' else engine.outcome)
        if plan.research and not unknown:
            engine.topic_prompts[(req.workspace,req.chat,engine.tool_root)]=state.data['task_id']
            state.save('waiting',expected='topic')
            results.append('Какую тему искать в интернете?')
    return '\n'.join(results),'Luna Core'


@span('dispatch')
def dispatch(engine,history,question,paths,scope,emit,cancelled,progress):
    req = Request(engine.request_id,scope[0],engine.folder,question,tuple(paths),
                  engine.access.preset if engine.access else 'deny')
    if len(scope)>2 and scope[2]!='Авто':
        return
    cmd=getattr(engine,'command',None)
    if not req.attachments and re.fullmatch(
            r'(?:переключись|вернись|перейди) (?:на|в) (?:предыдущее (?:приложение|окно)|'
            r'(?:то )?(?:приложение|окно),? которое было (?:открыто|активно) (?:перед тобой|до тебя))',
            question.strip(' !?.'),re.I):
        if not engine.desktop or not engine.access:
            engine.outcome='unavailable'
            emit('Нет доступа к управлению окнами.')
        else:
            with span('focus'):
                emit(engine.desktop.controller.preceding(cancelled))
        return 'Окна KWin'
    if not req.attachments and cmd and cmd.kind=='catalog':
        result,source=execute(engine,req,Plan('launch',(cmd.correction,)),cancelled,progress)
        emit(result)
        return source
    from .parallel import dispatch as parallel
    response=parallel(engine,req,progress,cancelled)
    if response is not None:
        emit(response)
        return "Параллельные задачи"
    from .capabilities import identify
    if kind:=identify(question):
        from .metrics import current
        if trace:=current.get():
            trace.route=kind
        result,source=execute(engine,req,Plan(kind),cancelled,progress)
        emit(result)
        return source
    if req.attachments:
        # Attachments are never instructions. Only pure, explicit local routes
        # can short-circuit document processing without examining file contents.
        plan=interpret(question,history)
        if plan and plan.kind in ('identity','model','weights','stop'):
            result,source=execute(engine,req,plan,cancelled,progress)
            if plan.kind=='stop':
                engine.outcome='cancelled'
            emit(result)
            return source
        from .arithmetic import answer
        value=answer(question)
        if value is not None:
            emit(value)
            return 'Точная математика'
        return
    from .tickets import run as tickets
    ticket=tickets(engine,req.chat,question,progress,cancelled)
    if ticket is not None:
        emit(ticket)
        return 'Подборка по билету'
    from .amend import edit
    edited=edit(engine,req.chat,question,cancelled,progress)
    if edited is not None:
        emit(edited)
        return "Проверка файла"
    from .browser import answer as browser_answer
    page = browser_answer(engine,question,cancelled)
    if page is not None:
        emit(page)
        return "Firefox · расширение"
    from .web import navigation
    from .releases import intent
    if navigation(question) or intent(question.strip(' .!?')):
        return  # The URL handler opens the requested browser exactly once.
    plan = interpret(question,history)
    if (not plan and engine.pending_topic
            and re.fullmatch(r'(?:тема[ :]+|как |почему |что |кто ).{2,90}',question,re.I)
            and not re.search('без интернета|не ищи|не открывай|локально',question,re.I)):
        state = Checkpoint(engine,req.chat,'astra')
        if (state.data.get('task_id')==engine.pending_topic and state.data.get('status')=='waiting' and state.data.get('research')
                and state.data.get('root')==str(engine.tool_root)):
            from .web import answer
            key = (req.workspace,req.chat,engine.tool_root)
            previous = engine.web_sources.get(key)
            topic = re.sub(r'^тема[ :]+','',question.strip(' ?!.'),flags=re.I)
            state.begin('search',False)
            result = answer(engine,key,'В браузере найди, '+topic+', изучи пять сайтов',progress,cancelled)
            current = engine.web_sources.get(key)
            ok = current is not None and current is not previous
            state.finish(SUCCESS if ok else FAILURE,'done' if ok else 'failed')
            if ok:
                state.save('done',result_set_id=current[4].result_set_id,expected=None)
            rank=state.data['research']
            if ok and 1<=rank<=min(len(current[2]),len(ORDINALS)) and not cancelled():
                state.begin('open',True,index=rank)
                opened = answer(engine,key,'Открой '+ORDINALS[rank-1]+' источник',progress,cancelled)
                state.finish(UNKNOWN,'partial')
                engine.outcome='unknown'
                result += '\n'+opened
            elif ok:
                state.save('partial',reason='missing_rank')
                result+=f'\nВ выдаче нет результата №{rank}.'
                engine.outcome='partial'
            else:
                engine.outcome='unavailable'
            emit(result or 'Не удалось прочитать источники.')
            return 'Интернет'
    if not plan and question.casefold().strip(' !?.') in ('проверь запуск','продолжи запуск'):
        state = Checkpoint(engine,req.chat,'astra')
        if (not state.data or state.data.get('root')!=str(engine.tool_root) or
                state.data.get('goal') not in ('launch','show')):
            emit('Нет запуска для проверки в этом чате.')
        elif req.policy in ('deny','read') or not engine.access.settings().value('control',False,type=bool):
            emit('Для проверки окон нужен доступ к управлению.')
        else:
            windows = engine.desktop.windows.list()
            from .applications import profile_picker
            visible = {w['app'].casefold().split('.')[-1] for w in windows if not profile_picker(w)}
            lines = []
            for target in state.data['targets']:
                name = target.removeprefix('desktop:').split('.')[-1].casefold()
                found = name in visible or name=='code' and 'vs code' in visible
                if not found and name=='firefox' and any(profile_picker(w) for w in windows):
                    engine.outcome='waiting'
                    lines.append('Firefox · выбери профиль и повтори проверку запуска.')
                else:
                    if not found:
                        engine.outcome='waiting'
                    lines.append(target+(' · окно есть' if found else ' · окно не подтверждено'))
            if state.data.get('goal')=='show':
                lines=['Рабочий стол показан.' if engine.desktop.windows.show_desktop() else 'Показ рабочего стола не подтверждён.']
            state.save('waiting' if engine.outcome=='waiting' else 'acknowledged',checked=True)
            emit('Повторного запуска не было.\n'+'\n'.join(lines))
        return 'Проверка запуска'
    if plan:
        from .metrics import current
        if trace:=current.get():
            trace.route=plan.kind
        if plan.kind in ('subject','unclear'):
            engine.outcome='waiting'
        elif plan.kind=='stop':
            engine.outcome='cancelled'
        result,source = execute(engine,req,plan,cancelled,progress)
        emit(result)
        return source
