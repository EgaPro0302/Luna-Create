"""Bounded local native-messaging client. A page is data, never an instruction."""
import json
import os
from pathlib import Path
import re
import socket
import time

STATES = {
    'selected':'Выбрана первая запись плейлиста. Воспроизведение не проверялось.',
    'permission':'Нажми значок Luna Astra в Firefox на нужной вкладке и повтори запрос.',
    'ready':'Firefox подключён. Вкладка разрешена.',
    'loading':'Страница ещё загружается.',
    'changed':'Вкладка или текст изменились. Прочитай страницу заново.',
    'missing':'Элемент или вкладка не найдены.',
    'switched':'Firefox подтвердил выбор вкладки. Для чтения разреши доступ значком Luna Astra.',
    'requested':'Запрос передан Firefox. Переход не подтверждён.',
    'unavailable':'Firefox не разрешил чтение этой страницы.',
    'offline':'Нет связи с расширением. Установи локальный хост и загрузи расширение Luna Astra в Firefox.',
}


def exchange(request,cancelled):
    path = Path(os.environ.get('XDG_RUNTIME_DIR','/nonexistent'))/'luna-astra-v1.sock'
    if cancelled():
        raise InterruptedError
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(.2)
        conn.connect(str(path))
        if cancelled():
            raise InterruptedError
        conn.sendall(json.dumps(request).encode()+b'\n')
        deadline=time.monotonic()+10
        data=bytearray()
        while len(data)<128000 and time.monotonic()<deadline:
            if cancelled():
                raise InterruptedError
            try:
                block=conn.recv(8192)
            except TimeoutError:
                continue
            if not block:
                reply=json.loads(data)
                if isinstance(reply,dict):
                    return reply
                break
            data.extend(block)
        raise TimeoutError


def answer(engine,text,cancelled):
    q=text.strip(' .!?')
    command={
        'выбери первую запись в плейлисте':'select',
        'что тут написано':'read','а что тут написано':'read','что здесь написано':'read',
        'прочитай активную вкладку':'read','что выделено на странице':'read',
        'прочитай третий абзац':'read','перескажи второй абзац':'read',
        'проверь расширение firefox':'status','обнови страницу':'reload',
        'назад':'back','перейди назад':'back','вернись вперед':'forward','вернись вперёд':'forward',
        'предыдущая вкладка':'previous','вернись к прошлой статье':'previous',
    }.get(q.casefold())
    params={}
    if match:=re.fullmatch(r'(?:найди на странице|прокрути до) (.{1,120})',q,re.I):
        command='find'
        params['text']=match[1]
    if match:=re.fullmatch(r'(первая|вторая|третья|четвертая|пятая) вкладка',q.casefold().replace('ё','е')):
        command='switch'
        params['index']='первая вторая третья четвертая пятая'.split().index(match[1])
    if not command:
        return
    from .web import mode
    if mode(engine.access) not in ('auto','ask'):
        return 'Доступ к браузеру отключён.'
    def request():
        if mode(engine.access) not in ('auto','ask'):
            raise InterruptedError
        try:
            return exchange(dict(op=command,**params),cancelled)
        except InterruptedError:
            raise
        except (OSError,ValueError):
            return {'state':'offline'}
    if command not in ('status','read'):
        with engine.desktop.controller.action('Firefox · '+command,cancelled,confirm=command=='select') as check:
            check()
            response=request()
    else:
        response=request()
    if cancelled() or mode(engine.access) not in ('auto','ask'):
        raise InterruptedError
    if response.get('state')!='read':
        return STATES.get(response.get('state'),STATES['unavailable'])
    paragraphs=response.get('text','').splitlines()
    if command=='find':
        return 'Firefox подтвердил прокрутку до текста.'
    if 'выделено' in q.casefold():
        body=response.get('selected','')
    elif 'абзац' in q.casefold():
        paragraphs=response.get('paragraphs',[])
        if not isinstance(paragraphs,list):
            return STATES['unavailable']
        index=2 if 'третий' in q.casefold() else 1
        body=paragraphs[index] if len(paragraphs)>index else ''
    else:
        body='\n'.join(paragraphs[:6])
    if not body:
        return 'В разрешённой вкладке нет запрошенного фрагмента.'
    return f"Firefox · вкладка {response['tab']} · фрагмент DOM\n"+body[:2300]
