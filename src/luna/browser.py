"""Bounded local native-messaging client. A page is data, never an instruction."""
import json
import os
from pathlib import Path
import re
import socket
import time

STATES = {
    'playing':'Воспроизведение подтверждено по изменению позиции плеера.',
    'paused':'Плеер подтвердил паузу.',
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
        'перескажи второй абзац':'read',
        'включи воспроизведение на вкладке':'play','запусти плеер на странице':'play',
        'поставь плеер на паузу':'pause','пауза на вкладке':'pause',
        'проверь расширение firefox':'status','обнови страницу':'reload',
        'назад':'back','перейди назад':'back','вернись вперед':'forward','вернись вперёд':'forward',
        'предыдущая вкладка':'previous','вернись к прошлой статье':'previous',
    }.get(q.casefold())
    params={}
    index=1
    if match:=re.fullmatch(r'(?:прочитай|покажи|назови) (\w+)(?:-й)? абзац(?: на странице)?',q,re.I):
        words='первый второй третий четвертый пятый шестой седьмой восьмой девятый десятый'.split()
        rank=match[1].casefold().replace('ё','е')
        if rank in words:
            index=words.index(rank)
        elif rank in {str(n) for n in range(1,11)}:
            index=int(rank)-1
        else:
            engine.outcome='waiting'
            return 'Укажи номер абзаца от 1 до 10.'
        command='read'
    if match:=re.fullmatch(r'(?:найди на странице|прокрути до) (.{1,120})',q,re.I):
        command='find'
        params['text']=match[1]
    if match:=re.fullmatch(r'(первая|вторая|третья|четвертая|пятая) вкладка',q.casefold().replace('ё','е')):
        command='switch'
        params['index']='первая вторая третья четвертая пятая'.split().index(match[1])
    if not command:
        return
    engine.outcome='unavailable'
    from .web import mode
    if mode(engine.access) not in ('auto','ask'):
        return 'Доступ к браузеру отключён.'
    categories=('browser','media') if command in ('select','play','pause') else ('browser',)
    if command in ('reload','back','forward','play','select'):
        categories+=('network',)
    generation=engine.access.generation
    decision=getattr(engine.access,'decision',None)
    def allowed(consume):
        return not decision or all(decision(c,'firefox',task=getattr(engine,'request_id',''),
                                         consume=consume) is not False for c in categories)
    if not allowed(False):
        return 'Доступ к Firefox запрещён в матрице прав.'
    def request():
        if generation!=engine.access.generation or not allowed(True):
            raise InterruptedError
        if mode(engine.access) not in ('auto','ask'):
            raise InterruptedError
        try:
            return exchange(dict(op=command,**params),cancelled)
        except InterruptedError:
            raise
        except (OSError,ValueError):
            return {'state':'offline'}
    if command not in ('status','read'):
        with engine.desktop.controller.action('Firefox · '+command,cancelled,confirm=command in ('select','play'),app='firefox') as check:
            check()
            response=request()
    else:
        response=request()
    if cancelled() or mode(engine.access) not in ('auto','ask'):
        raise InterruptedError
    if response.get('state')!='read':
        state=response.get('state')
        engine.outcome={'permission':'waiting','requested':'sent','selected':'partial',
                        'switched':'ok','ready':'ok','playing':'ok','paused':'ok'}.get(state,'unavailable')
        message=connection_hint() if state=='offline' else STATES.get(state,STATES['unavailable'])
        if command=='read':
            message+=' Для отдельной публичной версии скажи «Прочитай сайт» и укажи публичный HTTPS-адрес.'
        return message
    paragraphs=response.get('text','').splitlines()
    if command=='find':
        engine.outcome='ok'
        return 'Firefox подтвердил прокрутку до текста.'
    if 'выделено' in q.casefold():
        body=response.get('selected','')
    elif 'абзац' in q.casefold():
        paragraphs=response.get('paragraphs',[])
        if not isinstance(paragraphs,list):
            return STATES['unavailable']
        body=paragraphs[index] if len(paragraphs)>index else ''
    else:
        body='\n'.join(paragraphs[:6])
    if not body:
        return 'В разрешённой вкладке нет запрошенного фрагмента.'
    engine.outcome="ok"
    return f"Firefox · вкладка {response['tab']} · фрагмент DOM\n"+body[:2300]


def connection_hint():
    """Differentiate local installation from an unconnected temporary addon."""
    target=Path.home()/'.mozilla/native-messaging-hosts/luna.astra.json'
    try:
        record=json.loads(target.read_text())
        host=Path(record['path'])
        if (record.get('name')!='luna.astra' or not host.is_absolute() or
                not host.is_file() or not os.access(host,os.X_OK)):
            raise ValueError
    except FileNotFoundError:
        return 'Нет локального хоста Firefox. Из каталога Luna запусти python3 firefox/install.py, затем загрузи расширение.'
    except (OSError,ValueError,TypeError,KeyError):
        return 'Проверь путь и права host.py в манифесте luna.astra.json. Перезагрузи расширение Firefox.'
    return ('Локальный хост установлен, связи с расширением нет. Заверши выбор профиля Firefox. '
            'После перезапуска заново загрузи firefox/extension/manifest.json через about:debugging.')
