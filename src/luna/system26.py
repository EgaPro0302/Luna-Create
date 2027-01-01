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
    level=re.fullmatch(r'(?:(?:установи|поставь|сделай|измени) )?(яркость|(?:системную |системная )?громкость)(?: (?:на )?(\d{1,3})\s*%?)?',q)
    if not level:
        return
    light=level[1]=='яркость'
    if e.access.decision('control','powerdevil' if light else 'pipewire') is False:
        e.outcome='forbidden'
        return 'Управление запрещено.'
    if light:
        try:
            maximum=_bus('call',*LIGHT,'brightnessMax')[0]
            if maximum<=0:
                raise ValueError
        except ValueError:
            e.outcome='unavailable'
            return 'Нет доступной регулировки через KDE. Проверь кнопки монитора.'
        def read():
            return round(_bus('call',*LIGHT,'brightness')[0]*100/maximum)
    else:
        def read():
            value=run(['/usr/bin/wpctl','get-volume','@DEFAULT_AUDIO_SINK@'])
            return round(100*float(value.split()[1]))
    before=read()
    if not level[2] or before==int(level[2]):
        return f'{level[1].capitalize()} · {before}%'
    goal=int(level[2])
    if not (5 if light else 0)<=goal<=100:
        e.outcome='waiting'
        return 'Выбери от 5 до 100%.' if light else 'Выбери от 0 до 100%.'
    with ctl.action(f'{level[1]} · {before}% → {goal}%',cancelled,confirm=True,
                    app='powerdevil' if light else 'pipewire') as check:
        if read()!=before:
            raise ValueError('Уровень уже изменился. Проверь настройку.')
        check()
        e.effect_requested=True
        if light:
            _bus('call',*LIGHT,'setBrightness','i',str(round(goal*maximum/100)))
        else:
            run(['/usr/bin/wpctl','set-volume','@DEFAULT_AUDIO_SINK@',f'{goal}%'])
        check()
        after=read()
        if after!=goal:
            e.outcome='unknown'
            return f'Ожидалось {goal}%. Сейчас {after}%. Повтора не было.'
        return f'{level[1].capitalize()} · {after}%'
