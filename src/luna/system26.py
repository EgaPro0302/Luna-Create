"""Small fixed-effect OS adapters. No assistant-generated argv or shell parsing."""
import os
from pathlib import Path
import re
import shutil
import subprocess
from .audio import _bus

LIGHT=('org.kde.Solid.PowerManagement','/org/kde/Solid/PowerManagement/Actions/BrightnessControl',
       'org.kde.Solid.PowerManagement.Actions.BrightnessControl')
DESKTOP=('org.kde.KWin','/VirtualDesktopManager','org.kde.KWin.VirtualDesktopManager')

def diagnose(e):
    from .resources import memory,GIB
    from .config import VERSION
    from PySide6 import __version__ as qt
    bridge=Path(os.environ.get('XDG_RUNTIME_DIR','/nonexistent'))/'luna-astra-v1.sock'
    data=[f'Luna {VERSION} · PySide6 {qt}',os.getenv('XDG_SESSION_TYPE','Сеанс не определён'),
          f"Свободно памяти · {memory().get('MemAvailable',0)/GIB:.1f} ГиБ",
          'Firefox · '+('найден сокет, проверь расширение' if bridge.is_socket() else 'нет связи с расширением'),
          'Доступ · '+e.access.preset,
          'Захват · '+(e.screen.status_text if e.screen else 'не подключён')]
    for key in ('tesseract','wpctl','busctl','wl-copy','wl-paste'):
        data.append(key+' · '+('установлен' if shutil.which(key) else 'недоступен'))
    try:
        # Link status, no external probe and no transmission of private data.
        status=_bus('get-property','org.freedesktop.NetworkManager','/org/freedesktop/NetworkManager',
                    'org.freedesktop.NetworkManager','Connectivity',system=True)
        data.append('NetworkManager · '+{1:'нет сети',2:'нужен вход',3:'ограниченная сеть',4:'есть соединение'}.get(status,'статус неизвестен'))
    except ValueError:
        data.append('Состояние сети неизвестно. Проверь подключение KDE.')
    return '\n'.join(data)

def run(args,**kw):
    try:
        return subprocess.check_output(args,stderr=subprocess.DEVNULL,timeout=2,**kw)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError('Инструмент недоступен или нет ответа. Проверь состояние вручную.') from exc

def handle(e,text,state,cancelled,progress):
    q=text.strip(' .!?').casefold().replace('ё','е')
    if q in ('самодиагностика','проверь инструменты','диагностика инструментов'):
        return diagnose(e)
    if q in ('сколько места в этой папке','свободное место в этой папке','в терминале df','в терминале pwd'):
        from .file_tools import validate_root,directory_root
        if not e.access.allows(e.tool_root,'list_directory'):
            e.outcome='forbidden'
            return 'Разреши список файлов в выбранной папке.'
        path=validate_root(e.tool_root)
        with directory_root(path) as fd:
            if cancelled() or not e.access.allows(path,'list_directory') or not os.path.samestat(path.stat(),os.fstat(fd)):
                raise InterruptedError
            if q.endswith('pwd'):
                return str(path)
            st=os.fstatvfs(fd)
            return f'Доступно · {st.f_bavail*st.f_frsize/2**30:.2f} ГиБ'
    if re.match(r'^(?:выполни |запусти )?в терминале\b',q):
        e.outcome='unavailable'
        return 'Доступны только pwd и df для выбранной папки. Команда не запускалась.'
    if not e.desktop:
        return
    ctl=e.desktop.controller
    copy=re.fullmatch(r'(?:скопируй|помести) в буфер(?: обмена)? «([^«»]{1,2048})»[.!]?',text,re.I)
    if copy:
        if re.search('пароль|секрет|токен|password|token|api.key',copy[1],re.I):
            e.outcome='forbidden'
            return 'Секреты вводи вручную в нужном приложении.'
        with ctl.action('Заменить текст буфера обмена',cancelled,confirm=True,app='clipboard') as check:
            payload=copy[1].encode()
            check()
            e.effect_requested=True
            run(['/usr/bin/wl-copy','--type','text/plain;charset=utf-8'],input=payload)
            check()
            if payload==run(['/usr/bin/wl-paste','--no-newline','--type','text/plain;charset=utf-8']):
                return 'Скопировала.'
            e.outcome='unknown'
            return 'Буфер изменился. Повтора не было.'
    desk=re.fullmatch(r'(?:перейди|переключись) на (?:виртуальный )?рабочий стол (\d{1,2})',q)
    if desk:
        with ctl.action('Рабочий стол '+desk[1],cancelled,app='kwin') as check:
            items=_bus('get-property',*DESKTOP,'desktops')
            i=int(desk[1])-1
            if not 0<=i<len(items):
                e.outcome='not_found'
                return f'Доступно рабочих столов · {len(items)}.'
            target=items[i][1]
            if _bus('get-property',*DESKTOP,'current')!=target:
                if _bus('get-property',*DESKTOP,'desktops')!=items:
                    raise ValueError('Список рабочих столов изменился.')
                check()
                e.effect_requested=True
                _bus('set-property',*DESKTOP,'current','s',target)
            check()
            if _bus('get-property',*DESKTOP,'current')==target:
                return 'Активен рабочий стол '+desk[1]+'.'
            e.outcome='unknown'
            return 'KWin не подтвердил переключение.'
    # Resolve whole roles before the file router sees the word «файловый».
    if result:=application_request(e,q,state,cancelled,progress):
        return result
    if result:=window_request(e,q,state,cancelled):
        return result
    return level_request(e,q,state,cancelled)


def application_request(e,q,state,cancelled,progress):
    from . import applications as apps
    from .executive import execute,Request,Plan,resolve
    match=re.fullmatch(r'(?:открой|запусти) (?:мне )?(?:приложение )?(.+)',q)
    if not match:
        return
    body=match[1]
    options=re.split(r' (?:или|либо) ',body)
    if 2<=len(options)<=5:
        from .preflight import _app
        if all(re.fullmatch(r'[\w +()-]{1,60}',x) and (apps.role(x) or _app(x)) for x in options):
            key=e.folder,state['chat_id'],e.tool_root
            e.order_prompts[key]=dict(order='choice',options=options,generation=e.access.generation)
            e.outcome='waiting'
            return 'Что открыть — '+' или '.join(options)+'?'
    if re.search(r'["«»./:]|\b(?:не|нет|только|кроме|или|либо|если|вместо|файл|папку|документ)\b',body):
        return
    parts=re.split(r'(?:,? и |, )(?:открой |запусти )?',body) if not apps.role(body) else [body]
    kinds=[apps.role(part) for part in parts]
    # Single browsers are handled by navigator26, including preference management.
    if not any(k in ('directory','terminal') for k in kinds) and len(parts)==1:
        return
    if len(parts)>6:
        e.outcome='waiting'
        return 'Укажи до шести программ за один раз.'
    targets=[]
    for part,kind in zip(parts,kinds):
        target=apps.role_app(e,kind) if kind else resolve(part)
        if target in (None,'?'):
            if kind:
                e.outcome='waiting'
                return 'Не удалось определить обработчик для «'+part+'». Укажи приложение из меню KDE.'
            return
        if target not in targets:
            targets.append(target)
    request=Request(e.request_id,state['chat_id'],e.folder,q,(),e.access.preset)
    result,_=execute(e,request,Plan('launch',tuple(targets)),cancelled,progress)
    if e.outcome=='ok':
        for name in targets:
            browser=apps.app_id(name)
            if browser in apps.FLATPAK and state.get('browser')!=browser:
                for key in ('tab','previous_tab','visit','last_url'):
                    state.pop(key,None)
                state['browser']=browser
    return result


def window_request(e,q,state,cancelled):
    from . import applications as apps
    match=re.fullmatch(r'(сверни|минимизируй|разверни|восстанови|закрой|'
                       r'(?:переключись|вернись|перейди)(?: обратно)? (?:на|в|к))'
                       r'(?: (?:только )?(?:окно )?(.+?))?(?: на весь экран| обратно)?',q)
    if not match:
        return
    verb,name=match.groups()
    if name in ('обратно','его','ее','это окно','это приложение','окно','на весь экран'):
        name=None
    kind=apps.role(name) if name else None
    if verb=='закрой' and not name:
        return
    if verb.startswith(('переключись ','перейди ','вернись ')) and not kind and 'обратно' not in verb:
        # Keep the existing caption/ID matching path for explicitly named windows.
        return
    key=None
    if name:
        if kind and kind!='browser':
            key=apps.role_app(e,kind)
        elif not kind:
            key=apps.browser_key(name) or next((k for k,v in apps.CATALOG.items() if name in v),None)
            if not key:
                return
    e.outcome='waiting'
    if e.access.preset in ('deny','read'):
        e.outcome='forbidden'
        return 'Управление запрещено.'
    if key:
        key=apps.app_id(key)
    elif kind and kind!='browser':
        return 'Укажи точное приложение.'
    def fits(app):
        return app in apps.FLATPAK if kind=='browser' else (not key or key==app)
    items=e.desktop.windows.list()
    candidates=[w for w in items if fits(apps.window_app(w)) and w['app']!='Luna' and w['pid']!=os.getpid()]
    reference=next((x for x in state.get('window_history',[]) if fits(x[2])),None)
    if reference and reference[3]!=e.access.generation:
        reference=None
    if reference and (not name or kind=='browser' or 'обратно' in q or len(candidates)>1):
        candidates=[w for w in candidates if (w['id'],w['pid'],apps.window_app(w))==reference[:3]]
    elif not name:
        return 'Какое окно выбрать? Укажи название приложения.'
    if not candidates:
        e.outcome='not_found'
        return 'Не вижу прежнего окна. Укажи открытое приложение заново.'
    if len(candidates)>1:
        return 'Открыто несколько окон. Уточни заголовок нужного окна.'
    target=candidates[0]
    ctl=e.desktop.controller
    e.screen_scope=(e.folder,state['chat_id'],e.tool_root)
    if verb=='закрой':
        message=ctl.close_window(target,cancelled)
        e.outcome='ok'
        return message
    if verb in ('сверни','минимизируй'):
        operation='minimize'
    elif verb=='разверни' and ('на весь экран' in q or not target['minimized'] and 'обратно' not in q):
        operation='maximize'
    else:
        operation='restore'
    return ctl.change_window(target,operation,cancelled)


WPCTL='/usr/bin/wpctl'


def sink():
    snapshot=run([WPCTL,'inspect','@DEFAULT_AUDIO_SINK@'])
    node=re.search(rb'^id (\d+), type PipeWire:Interface:Node',snapshot)
    serial=re.search(rb'\bobject\.serial = "(\d+)"',snapshot)
    if not node or not serial or b'media.class = "Audio/Sink"' not in snapshot:
        raise ValueError('Не удалось определить активное устройство вывода PipeWire.')
    return node[1].decode(),serial[1].decode()


def level_request(e,q,state,cancelled):
    unit=r'(?:%|процент(?:ов|а)?|процентн(?:ых|ый|ого) пункт(?:а|ов)?)'
    name=r'(яркость|(?:системную |системная )?громкость)'
    absolute=re.fullmatch(r'(?:(?:установи|поставь|сделай|измени) )?'+name+r'(?: (?:на )?(\d{1,3})\s*'+unit+r'?)?',q)
    relative=re.fullmatch(r'(уменьши|увеличь|повысь|снизь)(?: '+name+r')?(?: еще)? на (\d{1,3})\s*'+unit,q)
    if not (absolute or relative):
        return
    previous=state.get('setting')
    follow=relative and not relative[2]
    if follow and (not previous or previous[2]!=e.access.generation):
        e.outcome='waiting'
        return 'Изменить системную громкость или яркость?'
    setting=previous[0] if follow else absolute[1] if absolute else relative[2]
    light=setting=='яркость'
    app='powerdevil' if light else 'pipewire'
    label='Яркость' if light else 'Громкость'
    if e.access.decision('control',app,task=e.request_id) is False:
        e.outcome='forbidden'
        return 'Управление запрещено.'
    e.outcome='unavailable'
    if light:
        try:
            maximum=_bus('call',*LIGHT,'brightnessMax')[0]
            if maximum<=0:
                raise ValueError
        except ValueError:
            return 'Нет доступной регулировки через KDE. Проверь кнопки монитора.'
        device=maximum
        def read():
            if _bus('call',*LIGHT,'brightnessMax')[0]!=maximum:
                raise ValueError('Изменилось устройство регулировки яркости.')
            return round(_bus('call',*LIGHT,'brightness')[0]*100/maximum)
    else:
        device=sink()
        def read():
            if sink()!=device:
                raise ValueError('Устройство вывода изменилось. Проверь панель KDE.')
            value=run([WPCTL,'get-volume',device[0]])
            match=re.search(rb'\b(\d+[.,]\d+)\b',value)
            if not match:
                raise ValueError('PipeWire не подтвердил громкость.')
            return round(float(match[1].replace(b',',b'.'))*100)
    before=read()
    if follow and previous[1]!=device:
        e.outcome='waiting'
        return 'Сменилось устройство. Уточни настройку заново.'
    if relative:
        goal=before+int(relative[3])*(-1 if relative[1] in ('уменьши','снизь') else 1)
    else:
        goal=int(absolute[2]) if absolute[2] else before
    if before==goal:
        state['setting']=(setting,device,e.access.generation)
        e.outcome='ok'
        return f'{label} · {before}%'
    if not (5 if light else 0)<=goal<=100:
        e.outcome='waiting'
        return 'Выбери от 5 до 100%.' if light else 'Выбери от 0 до 100%.'
    with e.desktop.controller.action(f'{label} · {before}% → {goal}%',cancelled,confirm=True,app=app) as check:
        if read()!=before:
            raise ValueError('Уровень уже изменился. Проверь настройку.')
        check()
        e.effect_requested=True
        e.outcome='unknown'
        if light:
            _bus('call',*LIGHT,'setBrightness','i',str(round(goal*maximum/100)))
        else:
            run([WPCTL,'set-volume',device[0],f'{goal}%'])
        for _ in range(8):
            check()
            after=read()
            if after==goal:
                state['setting']=(setting,device,e.access.generation)
                e.outcome='ok'
                return f'{label} · {after}%'
            e.desktop.controller.stop.wait(.07)
        return f'Ожидалось {goal}%. Сейчас {after}%. Повтора не было.'
