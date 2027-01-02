"""Resolve a short request against live applications, services and the current chat.

Surface names are data. The generator can propose a verb and a span of the
current user input. It cannot supply URLs, programs, permissions or commands.
"""
from dataclasses import dataclass
from http.client import HTTPException
import re
from time import monotonic
from urllib.parse import urlsplit

from . import applications, web
from .navigator26 import MUSIC, YOUTUBE, Session, first_result, _preferred, _reply
from .intent26 import _please


@dataclass(frozen=True)
class Goal:
    kind: str
    subject: str
    browser: str = ''


def services():
    """Reuse known service origins. Never infer a domain from an arbitrary word."""
    from .choices26 import SERVICE_NAMES
    rows = {name: YOUTUBE for name in ('youtube','ютуб','ютюб')}
    for (provider, _), address in MUSIC.items():
        host=urlsplit(address).hostname
        for label in SERVICE_NAMES.get(provider, (provider,)):
            rows[label]='https://'+host+'/'
    return rows


def clean(text):
    return ' '.join(text.casefold().replace('ё','е').split()).strip(' .!?, ')


def target(text):
    # Decompose navigation into subject, optional explicit handler and channel.
    if len(text)>180 or re.search(r'[«»"\x60/:@\\\n]', text):
        return
    q=clean(text)
    # A conversational navigation request must still identify one known
    # destination. Keep the explicit browser, and never search unknown slang.
    indirect=re.fullmatch(r'(?:мне бы|хочу|мне надо) (?:(?:щас|сейчас) )?(?:(?:зайти|попасть) )?(?:в|на) (.+?)(?: попасть| зайти)?',q)
    if indirect and indirect[1] in services():
        return Goal('site',indirect[1])
    q=re.sub(r'^(зайди|перейди)(?:-ка| ка)(?: ты)?(?: мне)? ',r'\1 ',q)
    q=re.sub(r' в новой вкладке$', '',q)
    m=re.fullmatch(r'(?:(?:в браузере|в интернете) )?(открой|запусти|зайди|перейди|откройте|открой-ка) (.+)',q)
    if not m:
        return
    body=m[2]
    explicit=q.startswith(('в браузере ','в интернете '))
    if re.search(r'\b(?:если|нет|не|кроме|без|или|потом|и|вместо|только|когда|сначала|отмена|стоп)\b',body):
        return
    words=body.split()
    while words and (words[0]=='мне' or _please(words[0].strip(','))):
        words.pop(0)
    while words and _please(words[-1].strip(',')):
        words.pop()
    body=' '.join(words).strip(', ')
    handler=''
    for suffix,pattern in ((True,r'(.+?) (?:в|через) (?:браузере? )?(.+)'),
                           (False,r'(?:в|через) (?:браузере? )?(.+?) (.+)')):
        match=re.fullmatch(pattern,body)
        if not match:
            continue
        name, app=(match[1],match[2]) if suffix else (match[2],match[1])
        browser=applications.browser_key(app)
        if app in ('браузере','браузер','интернете') or browser:
            explicit=True
            handler=browser or ''
            body=name
            break
    if m[1] in ('зайди','перейди'):
        body=re.sub(r'^(?:на|во|в) ', '',body)
    if body.startswith(('сайт ','страницу ')):
        explicit=True
        body=body.split(' ',1)[1]
    if not re.fullmatch(r'[а-яa-z0-9][а-яa-z0-9 .-]{0,62}',body):
        return
    if body in ('вкшечку','вкшку'):
        body='вк'
    if body in services():
        return Goal('site',body,handler)
    if explicit and web.safe_url('https://'+body+'/'):
        return Goal('site',body,handler)
    if explicit and not web.PRIVATE.search(body) and not re.search(r'\b(?:вкладк\w*|предыдущ\w*|следующ\w*|рабоч\w*|окно|перв\w*|втор\w*|папк\w*|приложени\w*|настройк\w*|плеер|результат\w*)\b',body):
        from .releases import intent
        if not web.navigation(text) and not intent(q) and ' ' not in body and '.' not in body:
            return Goal('discover',body,handler)


def visit(e,goal,state,cancelled,progress):
    if not e.desktop or not e.access:
        return _reply(e,'unavailable','Управление браузером не подключено.')
    if e.access.preset in ('deny','read') or web.mode(e.access) not in ('ask','auto'):
        return _reply(e,'forbidden','Открытие сайтов запрещено. Проверь доступ к Интернету и управлению в настройках Luna.')
    app=goal.browser or state.get('browser') or _preferred(e)
    if not app:
        state['choose_site_browser']=(goal,e.access.generation,monotonic()+120)
        return _reply(e,'waiting','Какой браузер использовать для «'+goal.subject+'»?')
    if app not in applications.FLATPAK:
        return _reply(e,'unavailable','Обработчик HTTPS не распознан. Укажи браузер.')
    url=services().get(goal.subject) or 'https://'+goal.subject+'/'
    discovery=goal.kind=='discover'
    if not discovery and not web.safe_url(url):
        return _reply(e,'waiting','Нужен проверяемый публичный адрес сайта.')
    session=Session(e,state,cancelled,progress)
    session.app=app
    e.outcome='unavailable'
    try:
        if discovery:
            if web.PRIVATE.search(goal.subject) or not re.fullmatch('[а-яa-z0-9 -]{2,52}',goal.subject):
                return _reply(e,'waiting','Укажи публичный адрес без личных данных.')
            with session.permit('Поиск публичного сайта · '+goal.subject,network=True):
                progress('','Сверяю имя сайта с обычными результатами поиска')
                rows=web.public_results(goal.subject,session.check)
                url,_=first_result(goal.subject,rows)
                session.check()
            if not url:
                return _reply(e,'waiting','Однозначного совпадения домена нет. Укажи точный публичный HTTPS-адрес.')
            return offer(e,Goal('site',urlsplit(url).hostname,app),state)
        with session.permit('Сайт · '+url+' · '+app,network=True):
            if app!=state.get('browser') and state.get('browser'):
                for k in ('visit','tab','previous_tab','last_url'):
                    state.pop(k,None)
            progress('','Проверяю вкладку и браузер · '+app)
            if state.get('visit')==url and not state.get('tab') and app!='firefox':
                return _reply(e,'sent','Адрес уже передан в '+app+'. Повторно вкладку не открывала. Загрузка не проверена.')
            result=session.visit(url)
            if e.outcome!='ok' and state.get('visit')==url:
                result=urlsplit(url).hostname+' · '+result
            return result
    except InterruptedError:
        raise
    except (OSError,HTTPException):
        return _reply(e,'unavailable','Не удалось установить соединение. Проверь сеть и текущую вкладку.')
    except ValueError as exc:
        status='forbidden' if re.search(r'запрещ|отключ|не разреш',str(exc),re.I) else 'unavailable'
        return _reply(e,status,str(exc))


def offer(e,goal,state):
    from .executive import resolve
    if goal.kind=='app':
        identity=resolve(goal.subject)
        if identity in (None,'?'):
            return _reply(e,'waiting','Уточни название программы, как в меню KDE.')
        description='Запустить приложение «'+goal.subject+'»'
    elif goal.kind=='site':
        identity=services().get(goal.subject,'https://'+goal.subject+'/')
        if not web.safe_url(identity):
            return _reply(e,'waiting','Укажи точный публичный адрес.')
        description='Открыть '+identity+(' в '+goal.browser if goal.browser else ' в браузере')
    elif goal.kind=='files':
        identity=e.tool_root
        if not identity:
            return _reply(e,'waiting','Выбери папку для поиска.')
        description='Найти файлы с именем «'+goal.subject+'» в выбранной папке и её подпапках'
    elif goal.kind=='discover':
        identity=goal.subject
        description='Найти публичный сайт «'+goal.subject+'» в интернете'
    else:
        return
    state['proposed_goal']=(goal,identity,e.access.generation,monotonic()+90)
    return _reply(e,'waiting',description+'?')


def handle(e,text,state,cancelled,progress):
    q=clean(text)
    choice=state.pop('choose_site_browser',None)
    pending=state.pop('proposed_goal',None)
    if choice and (app:=applications.browser_key(q)):
        goal,rights,expires=choice
        if rights!=e.access.generation or monotonic()>expires:
            return _reply(e,'waiting','Выбор устарел. Повтори просьбу.')
        return visit(e,Goal(goal.kind,goal.subject,app),state,cancelled,progress)
    if pending and q in ('нет','отмена','не надо'):
        return _reply(e,'cancelled','Предложение отменено.')
    if pending and q in ('да','давай','открывай','подтверждаю'):
        goal,identity,rights,expires=pending
        if rights!=e.access.generation or monotonic()>expires:
            return _reply(e,'waiting','Изменился доступ или истекло время. Повтори просьбу.')
        if goal.kind=='files':
            if e.tool_root!=identity:
                return _reply(e,'waiting','Папка поиска изменилась. Уточни запрос.')
            from .files26 import handle as search
            return search(e,'Найди файлы «'+goal.subject+'» только здесь',state,cancelled,progress)
        if goal.kind=='app':
            from .executive import resolve,execute,Request,Plan
            if resolve(goal.subject)!=identity:
                return _reply(e,'waiting','Изменилось приложение. Уточни его заново.')
            request=Request(e.request_id,state['chat_id'],e.folder,text,(),e.access.preset)
            return execute(e,request,Plan('launch',(identity,)),cancelled,progress)[0]
        if goal.kind=='site' and services().get(goal.subject,'https://'+goal.subject+'/')!=identity:
            return _reply(e,'waiting','Адрес изменился. Укажи его заново.')
        return visit(e,goal,state,cancelled,progress)
    goal=target(text)
    if goal:
        return visit(e,goal,state,cancelled,progress)

# The model sees only the current untrusted utterance and the small tool schema.
# It proposes a target, never an authorization. All effects go through a new
# turn and the same preflight/permission checks as the direct action.
SCHEMA={
    'type':'object','additionalProperties':False,'required':['intent','subject'],
    'properties':{'intent':{'type':'string','enum':['application','website','files','chat']},
                  'subject':{'type':'string','maxLength':64}}
}
def candidate(text):
    """Unresolved operator requests only. Avoid routing ordinary chat twice."""
    q=clean(text)
    if len(q)>180 or not re.fullmatch(r'[а-яa-z0-9 ,+_-]+',q):
        return False
    if re.search(r'\b(?:почему|объясни|придумай|обсуди|расскажи|напиши|подскажи|пример|цитата|'
                 r'что|как|зачем|когда|ли|если|не|нет|ни|без|вместо|или|кроме|отмена|потом|'
                 r'удали|отправь|купи|заплати|установи|переименуй|выключи|запиши|загрузить)\b',q):
        return False
    return bool(re.search(r'\b(?:откр\w*|запус\w*|включ\w*|вруб\w*|зайд\w*|перей\w*|'
                          r'покаж\w*|програм\w*|приложен\w*|брауз\w*|сайт\w*|найд\w*|'
                          r'поищ\w*|отыщ\w*|файл\w*|документ\w*|окно|загруз\w*|хочу|надо|нуж\w*)\b',q))


def proposal(data,text):
    if (type(data)!=dict or set(data)!={'intent','subject'} or
            not all(type(v)==str for v in data.values())):
        raise ValueError('Нужны только поля intent и subject.')
    kind,name=data['intent'],data['subject']
    if kind=='chat' and not name:
        return
    if not candidate(text) or not re.fullmatch(r'[а-яёa-z0-9][а-яёa-z0-9 +_-]{0,62}',name,re.I):
        raise ValueError('Укажи одно название или chat.')
    if not re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',text):
        raise ValueError('Дословно скопируй название из текущей просьбы.')
    if kind=='application':
        from .executive import resolve
        if resolve(name) not in (None,'?'):
            return Goal('app',name)
        if clean(name) in services():
            return Goal('site',clean(name))
        raise ValueError('В списке программ такого имени нет.')
    if kind=='website':
        return Goal('site' if clean(name) in services() else 'discover',clean(name))
    if kind=='files':
        if not re.search(r'\b(?:файл(?:ы|а|ов)?|документ\w*)\b',text,re.I):
            raise ValueError('Нет явного указания на локальный файл.')
        return Goal('files',name)
    raise ValueError('Неизвестный вид запроса.')


def allowed_intents(e):
    # Re-observe the policy on every proposal. Never consume a permission here.
    options=['chat']
    if e.desktop and e.access.preset not in ('deny','read'):
        options.append('application')
        if web.mode(e.access) in ('ask','auto') and e.access.decision('network') is not False:
            options.append('website')
    if e.tool_root and not e.access.blocked('list_directory'):
        options.append('files')
    return options


def infer(e,client,text,state,cancelled,progress,*,previous=''):
    from .tools import complete,_parse
    from copy import deepcopy
    progress('','Определяю цель и объект')
    generation=e.access.generation
    explicit_files=re.fullmatch(r'(?:(?:мне|я) )?(?:(?:бы|нужно|надо|хочу) )?(?:найти|отыскать|поискать) (?:файлы?|документы?) (?:с именем|по имени|с названием) (.{1,64})',text.strip(' .!?'),re.I)
    for attempt in range(2):
        if cancelled() or e.access.generation!=generation:
            raise InterruptedError
        options=allowed_intents(e)
        if options==['chat']:
            break
        schema=deepcopy(SCHEMA)
        schema['properties']['intent']['enum']=options
        descriptions={'application':'открыть программу','website':'перейти на сайт',
                      'files':'найти локальные файлы по имени','chat':'остальное или вопрос'}
        system=('Выбери одно действие. '+', '.join(k+' — '+descriptions[k] for k in options)+
                '. В subject скопируй точное название объекта из просьбы без глагола и предлога, '
                'сохрани регистр. Для chat оставь пустую строку. Верни только JSON.')
        if explicit_files and 'files' in options:
            system+=' Для поиска по имени выбери files. Копируй только название после слов «с именем» или «по имени».'
        if previous:
            system+=' Проверен предыдущий шаг '+previous+'.'
        if attempt:
            system+=' Проверь поля. Объект должен дословно встречаться в запросе.'
        try:
            raw=complete(client,e.model,[dict(role='system',content=system),
               dict(role='user',content=text)],80,
               response_format={'type':'json_schema','json_schema':dict(name='goal',schema=schema)})
            if cancelled() or e.access.generation!=generation:
                raise InterruptedError
            data=_parse(raw)
            goal=proposal(data,text)
            if explicit_files and 'files' in options and (
                    not goal or goal.kind!='files' or goal.subject!=explicit_files[1]):
                raise ValueError
            if goal is None:
                break
            if data['intent'] not in options or goal.kind in ('site','discover') and 'website' not in options:
                raise ValueError
            return offer(e,goal,state)
        except ValueError:
            continue
    if explicit_files:
        return _reply(e,'waiting','Не смогла подтвердить имя файла. Уточни его в кавычках.')
    if re.match(r'^(?:открой|запусти|зайди|перейди)\b',clean(text)):
        return _reply(e,'waiting','Что открыть — приложение из меню, файл или сайт? Уточни название.')
