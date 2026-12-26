"""Public encyclopedia only. No browser cookies, model-generated queries or redirects."""
import ipaddress
import json
import re
import socket
import ssl
import time
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urlencode

HOST = 'ru.wikipedia.org'
AGENT = 'Luna/0.3 (https://github.com/EgaPro0302/Luna-Create)'
REQUEST = re.compile(r'^(?:луна,? )?(?:(?:найди|поищи|посмотри|проверь|узнай|найди ссылки) '
                     r'(?:в интернете|в сети|онлайн|в гугле)|загугли|сверь источники)\b[ :,]*(.*)',re.I)
PRIVATE = re.compile(r'парол|секрет|токен|ключ|файл|папк|документ|вложени|скрин|буфер|проект|чат|'
                     r'почт|телефон|адрес|код |паспорт|билет|личн|рабочем столе|\b(?:мой|мо[еёяи]\w*|мне|меня|наш\w*)\b|'
                     r'\d{5}|\b\w*\d\w*[a-zа-я]\w*\b|\b[a-zа-я]+\d+\b',re.I)


class PublicConnection(HTTPSConnection):
    def connect(self):
        # Connect to the checked numeric address, retain TLS hostname verification.
        records = socket.getaddrinfo(self.host,443,type=socket.SOCK_STREAM)
        addresses = [ipaddress.ip_address(row[4][0]) for row in records]
        if not addresses or any(not ip.is_global or ip.is_multicast or getattr(ip,'ipv4_mapped',None)
                                for ip in addresses):
            raise ValueError('Непубличный адрес заблокирован.')
        ip = next((ip for ip in addresses if ip.version==4),addresses[0])
        raw = socket.create_connection((str(ip),443),timeout=self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def fetch(params,check):
    path = '/w/api.php?'+urlencode(dict(action='query',format='json',formatversion=2,**params))
    conn = PublicConnection(HOST,timeout=4)
    try:
        check()
        conn.connect()
        check()
        conn.request('GET',path,headers={'User-Agent':AGENT,'Accept-Encoding':'identity'})
        response = conn.getresponse()
        if response.status!=200:
            raise ValueError(f'Википедия недоступна (HTTP {response.status}).')
        if response.headers.get_content_type()!='application/json' or response.getheader('Content-Encoding','identity')!='identity':
            raise ValueError('Неожиданный формат ответа.')
        data = bytearray()
        while True:
            check()
            chunk = response.read1(16384)
            if not chunk:
                break
            data.extend(chunk)
            if len(data)>512000:
                raise ValueError('Слишком большой ответ.')
        check()
        return json.loads(data)['query']
    finally:
        conn.close()


def mode(access):
    if not access or access.preset=='deny':
        return 'off'
    return access.settings().value('internet','ask')


def answer(engine,key,text,progress,cancelled):
    q = text.strip(' .!?')
    match = REQUEST.fullmatch(q)
    auto = re.fullmatch(r'когда вышла последняя версия firefox|что изменилось сегодня в fedora',q,re.I)
    if not match and not auto:
        return
    policy = mode(engine.access)
    if policy not in ('ask','auto') or re.search('без интернета|локально|не открывай сайт',q,re.I):
        return 'У меня нет доступа к сети для этого запроса.'
    if auto and policy!='auto':
        return 'Нужны свежие данные. Проверить в интернете?'
    topic = match[1] if match else q
    topic = re.sub(r',? (?:и объясни коротко|но не открывай браузер)$','',topic,flags=re.I)
    topic = re.sub(r'^что (?:было|происходило) в (\d{4}) году в (.+)$',r'\2 \1',topic,flags=re.I)
    if not topic:
        return 'Что поискать в интернете?'
    if not re.fullmatch(r'[а-яёa-z0-9 -]{2,100}',topic,re.I) or PRIVATE.search(topic):
        return 'Укажи короткую публичную тему без личных данных, путей и имён файлов.'
    deadline = time.monotonic()+18
    def check():
        if cancelled() or mode(engine.access)!=policy:
            raise InterruptedError
        if time.monotonic()>deadline:
            raise TimeoutError
    try:
        progress('','Ищу в русской Википедии')
        check()
        hits = fetch(dict(list='search',srsearch=topic,srlimit=3,srprop=''),check)['search']
        ids = [str(int(row['pageid'])) for row in hits]
        if not ids:
            return 'В русской Википедии совпадений нет.'
        links = 'найди ссылки' in q.casefold()
        if not links:
            progress('','Читаю статьи')
            check()
            pages = fetch(dict(prop='extracts',exintro=1,explaintext=1,exchars=650,exlimit=3,
                               pageids='|'.join(ids)),check)['pages']
            extracts = {str(p['pageid']):p.get('extract','') for p in pages}
        check()
        lines = []
        for hit,idx in zip(hits,ids):
            url = 'https://'+HOST+'/?curid='+idx
            excerpt = '' if links else ' '.join(extracts.get(idx,'').split())
            if not links and not excerpt:
                continue
            lines.append(f"{hit['title']}\n"+(excerpt+'\n' if excerpt else '')+url)
        if not lines:
            return 'Ссылки найдены, но прочитать введения статей не удалось.'
        header = 'Ссылки без чтения' if links else 'Фрагменты введений статей'
        return header+' · Русская Википедия (CC BY-SA)\n\n'+'\n\n'.join(lines)
    except InterruptedError:
        raise
    except TimeoutError:
        return 'Истекло время ожидания сети.'
    except ssl.SSLError:
        return 'Не удалось проверить защищённое соединение.'
    except (OSError,HTTPException):
        return 'Нет соединения с Википедией. Локальные команды доступны.'
    except (KeyError,TypeError,json.JSONDecodeError):
        return 'Не удалось разобрать ответ Википедии.'
