"""Public sources only. No browser cookies, model-generated queries or redirects."""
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


def public_ip(host):
    records = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(row[4][0]) for row in records]
    if not addresses or any(not ip.is_global or ip.is_multicast or getattr(ip,'ipv4_mapped',None)
                            for ip in addresses):
        raise ValueError('Непубличный адрес заблокирован.')
    return next((ip for ip in addresses if ip.version==4),addresses[0])


class PublicConnection(HTTPSConnection):
    def connect(self,check):
        # Connect to the checked numeric address, retain TLS hostname verification.
        ip = public_ip(self.host)
        check()
        raw = socket.create_connection((str(ip),443),timeout=self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def fetch(params,check):
    path = '/w/api.php?'+urlencode(dict(action='query',format='json',formatversion=2,**params))
    return json.loads(download(HOST,path,check,'application/json'))['query']


def download(host,path,check,mime):
    from threading import Event,Thread
    conn = PublicConnection(host,timeout=4)
    finished = Event()
    watcher = None
    def watch(stream):
        # A read may block before headers or between chunks. This worker only
        # closes the current socket. It never issues requests or touches Qt UI.
        while not finished.wait(.04):
            try:
                check()
            except (InterruptedError,TimeoutError):
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
    try:
        check()
        conn.connect(check)
        check()
        watcher = Thread(target=watch,args=(conn.sock,),name='Luna-public-read')
        watcher.start()
        check()
        conn.request('GET',path,headers={'User-Agent':AGENT,'Accept-Encoding':'identity'})
        with conn.getresponse() as response:
            check()
            if response.status!=200:
                raise ValueError(f'Источник недоступен (HTTP {response.status}).')
            if response.headers.get_content_type()!=mime or response.getheader('Content-Encoding','identity')!='identity':
                raise ValueError('Неожиданный формат ответа.')
            length = response.length
            if length is not None and length>512000:
                raise ValueError('Слишком большой ответ.')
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
            if length is not None and len(data)!=length:
                raise ValueError('Загрузка прервалась. Содержимое не подтверждено.')
            return bytes(data)
    except (OSError,HTTPException):
        check()
        raise
    finally:
        finished.set()
        if watcher and watcher.ident is not None:
            watcher.join()
        conn.close()


def mode(access):
    if not access or access.preset=='deny':
        return 'off'
    return access.settings().value('internet','ask')


def evidence(text,year):
    """Select whole sentences mentioning the requested year, preserving ranges."""
    if not year:
        return text[:650]
    lines = []
    for line in text.splitlines():
        if line.startswith('==') and re.search(r'Литература|Примечания|Ссылки',line):
            break
        for sentence in re.split(r'(?<=[.!?])\s+(?=[А-ЯЁA-Z«])',line):
            if re.search(r'\b'+year+r'\b',sentence) and len(sentence)>38:
                lines.append(sentence)
    lines.sort(key=lambda s: (not re.search(r'\b'+year+r' (?:году|года|г\.)',s),len(s)))
    return ' '.join(lines[:2])[:750]


def dated_topic(topic):
    topic = re.sub(r'^что (?:было|происходило) в (.+) в (\d{4}) году$',r'\1 \2',topic,flags=re.I)
    return re.sub(r'^что (?:было|происходило) в (\d{4}) году в (.+)$',r'\2 \1',topic,flags=re.I)


def compare(excerpts,urls):
    """Match only identical predicates. Different dates alone do not prove conflict."""
    if len(excerpts)<2 or not all(excerpts[:2]):
        return 'Нужны два прочитанных источника. Укажи две публичные HTTPS-ссылки.'
    left,right = excerpts[:2]
    if left==right or urls[0]==urls[1]:
        return 'Тексты совпадают. Два независимых подтверждения не установлены.'
    def claims(body):
        result = {}
        for sentence in re.split(r'(?<=[.!?])\s+|\n',body):
            normalized = ' '.join(sentence.casefold().split()).strip(' .!?')
            if len(normalized)<10:
                continue
            key = re.sub(r'\b\d+(?:[.,]\d+)?\b','#',normalized)
            if len(key.replace('#',''))>=8:
                result.setdefault(key,set()).add(normalized)
        return result
    a,b = claims(left),claims(right)
    same,different = [],[]
    for key in a:
        if key not in b:
            continue
        same.extend(sorted(a[key]&b[key]))
        if '#' in key and a[key].isdisjoint(b[key]) and len(a[key])==len(b[key])==1:
            different.append('1. '+next(iter(a[key]))+'\n2. '+next(iter(b[key])))
    lines = ['Совпадает в обоих фрагментах\n'+'\n'.join(same[:2])] if same else []
    if different:
        lines.append('Различаются числа в одинаковых формулировках\n'+'\n'.join(different[:2]))
    if not lines:
        lines.append('Дословных совпадений и сопоставимых числовых утверждений не нашла.')
    lines.append('Сравнены только прочитанные фрагменты. Независимость источников не проверена.')
    return '\n\n'.join(lines+[f'{i}. {body[:220]}\n{url}' for i,(body,url) in enumerate(zip(excerpts[:2],urls),1)])


def remember_sources(engine,key,topic,urls,excerpts=()):
    now = time.monotonic()
    for old,data in tuple(engine.web_sources.items()):
        if now-data[0]>900:
            engine.web_sources.pop(old,None)
    if len(engine.web_sources)>=16:
        engine.web_sources.pop(next(iter(engine.web_sources)))
    engine.web_sources[key] = now,topic,tuple(urls),tuple(excerpts)


def answer(engine,key,text,progress,cancelled):
    q = text.strip(' .!?')
    match = REQUEST.fullmatch(q)
    firefox = re.fullmatch(r'(?:найди (?:последнюю )?стабильную версию firefox(?:,? укажи дату и официальный источник)?|когда вышла последняя версия firefox)',q,re.I)
    direct = re.fullmatch(r'(прочитай|открой|перескажи)(?: сайт| ссылку)? (https://[^ ]+)',q,re.I)
    follow = re.fullmatch(r'(?:а )?(?:теперь только про|что тогда было в) ([а-яё -]{3,48})',q,re.I)
    opening = re.fullmatch(r'открой (первый|второй|третий) источник',q,re.I)
    pair = re.fullmatch(r'сравни(?: сведения из)?(?: статьи| две статьи)? (https://\S+) (?:и |с )?(https://\S+)',q,re.I)
    again = re.fullmatch(r'сравни(?: сведения из)? (?:этих двух статей|эти статьи|первые два источника|источники)',q,re.I)
    if not any((match,firefox,direct,follow,opening,pair,again)):
        return
    policy = mode(engine.access)
    if policy not in ('ask','auto') or re.search('без интернета|локально|не открывай сайт',q,re.I):
        return 'У меня нет доступа к сети для этого запроса.'
    if firefox and policy!='auto' and not q.lower().startswith('найди'):
        return 'Нужны свежие данные. Скажи «Найди последнюю стабильную версию Firefox».'
    previous = engine.web_sources.get(key)
    if opening or follow or again:
        if not previous or time.monotonic()-previous[0]>900:
            return 'Сначала уточни тему или запроси новый список источников.'
    if again:
        return compare(previous[3],previous[2])
    if not opening:
        engine.web_sources.pop(key,None)
    topic = match[1] if match else ''
    if follow:
        if not previous[1]:
            return 'Уточни тему поиска.'
        topic = previous[1]+' '+follow[1]
    if match or follow:
        topic = re.sub(r',? (?:и объясни коротко|но не открывай браузер)$','',topic,flags=re.I)
        topic = dated_topic(topic)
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
        check()
        if opening:
            index = ('первый','второй','третий').index(opening[1].casefold())
            if index>=len(previous[2]):
                return 'В списке нет такого номера.'
            return open_url(previous[2][index],check)
        if pair:
            urls = pair.groups()
            if not all(map(safe_url,urls)):
                return 'Нужны две публичные HTTPS-ссылки без параметров.'
            if urls[0]==urls[1]:
                return 'Обе ссылки одинаковы. Укажи вторую статью.'
            texts = []
            for i,url in enumerate(urls):
                check()
                progress('',f'Читаю источник {i+1} из 2')
                texts.append(read_article(url,check))
            check()
            remember_sources(engine,key,'',urls,texts)
            return compare(texts,urls)
        if firefox:
            return release(engine,key,check)
        if direct:
            url = direct[2]
            if not safe_url(url):
                return 'Нужна публичная HTTPS-ссылка без параметров и личных данных.'
            if direct[1].casefold()=='открой':
                return open_url(url,check)
            return article(engine,key,url,check)
        progress('','Ищу в русской Википедии')
        check()
        hits = fetch(dict(list='search',srsearch=topic,srlimit=3,srprop=''),check)['search']
        year_match = re.search(r'\b[12]\d{3}\b',topic)
        year = year_match[0] if year_match else ''
        if follow:
            from .memory import terms
            focus = terms(follow[1])
            hits = [h for h in hits if focus and focus<=terms(h['title'])]
        ids = [str(int(row['pageid'])) for row in hits]
        if not ids:
            return 'В русской Википедии не нашла статей по уточнённой теме.'
        links = 'найди ссылки' in q.casefold()
        if not links:
            progress('','Читаю статьи')
            check()
            if follow and year:
                # The introduction seldom includes the entire chronology.
                pages = fetch(dict(prop='extracts',explaintext=1,pageids=ids[0]),check)['pages']
            else:
                pages = fetch(dict(prop='extracts',exintro=1,explaintext=1,exchars=950,exlimit=3,
                                   pageids='|'.join(ids)),check)['pages']
            extracts = {str(p['pageid']):evidence(p.get('extract',''),year) for p in pages}
        check()
        lines,urls,excerpts = [],[],[]
        for hit,idx in zip(hits,ids):
            url = 'https://'+HOST+'/?curid='+idx
            excerpt = '' if links else ' '.join(extracts.get(idx,'').split())
            if not links and not excerpt:
                continue
            urls.append(url)
            excerpts.append(excerpt)
            lines.append(f"{hit['title']}\n"+(excerpt+'\n' if excerpt else '')+url)
        if not lines:
            if year:
                return f'Статьи найдены, но сведения за {year} год в прочитанном тексте не подтверждены.'
            return 'Ссылки найдены, но прочитать введения статей не удалось.'
        remember_sources(engine,key,topic,urls,excerpts)
        header = 'Ссылки без чтения' if links else 'Фрагменты статей'
        return header+' · Русская Википедия (CC BY-SA)\n\n'+'\n\n'.join(lines)
    except InterruptedError:
        raise
    except TimeoutError:
        return 'Истекло время ожидания сети.'
    except ssl.SSLError:
        return 'Не удалось проверить защищённое соединение.'
    except (OSError,HTTPException):
        return 'Нет соединения с сайтом. Локальные команды доступны.'
    except (KeyError,TypeError,AttributeError,json.JSONDecodeError,UnicodeError):
        return 'Не удалось разобрать ответ сайта.'


def safe_url(url):
    from urllib.parse import urlsplit
    if not re.fullmatch(r'https://[a-z0-9.-]{3,180}(?:/[a-zA-Z0-9_./~-]{0,300})?',url):
        return False
    host = urlsplit(url).hostname
    return bool(host and re.fullmatch(r'(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,24}',host)
                and not host.endswith(('.local','.internal','.localhost','.home','.lan'))
                and not re.search(r'[a-zA-Z0-9_-]{32,}',urlsplit(url).path))


def open_url(url,check):
    from PySide6.QtCore import QProcess
    check()
    from urllib.parse import urlsplit
    public_ip(urlsplit(url).hostname)
    check()
    ok,_ = QProcess.startDetached('/usr/bin/firefox',[url])
    return 'Адрес передан Firefox. Загрузка не проверена.' if ok else 'Не удалось запустить Firefox.'


def release(engine,key,check):
    host = 'product-details.mozilla.org'
    paths = ['/1.0/firefox_versions.json']
    def read():
        return json.loads(download(host,paths[-1],check,'application/json'))
    version = read()['LATEST_FIREFOX_VERSION']
    if not re.fullmatch(r'\d+\.\d+(?:\.\d+)?',version):
        raise ValueError('Не удалось подтвердить номер версии.')
    kind = 'major' if version.endswith('.0') and version.count('.')==1 else 'stability'
    paths.append('/1.0/firefox_history_'+kind+'_releases.json')
    date = read().get(version,'дату подтвердить не удалось')
    urls = tuple('https://'+host+path for path in paths)
    check()
    remember_sources(engine,key,'',urls)
    return f'Firefox {version} · {date}\nMozilla\n'+'\n'.join(urls)


def read_article(url,check):
    from html.parser import HTMLParser
    from urllib.parse import urlsplit,quote
    class Paragraphs(HTMLParser):
        def __init__(self):
            super().__init__()
            self.skip = []
            self.current = None
            self.rows = []

        def handle_starttag(self,tag,attrs):
            if tag in ('script','style','nav','footer','form','aside','template','noscript','svg'):
                self.skip.append(tag)
            if tag=='p' and not self.skip:
                self.current = []

        def handle_endtag(self,tag):
            if self.skip and self.skip[-1]==tag:
                self.skip.pop()
            if tag=='p' and self.current is not None:
                line = ' '.join(''.join(self.current).split())
                if len(line)>45:
                    self.rows.append(line[:480])
                self.current = None

        def handle_data(self,data):
            if not self.skip and self.current is not None:
                self.current.append(data)

    address = urlsplit(url)
    body = download(address.hostname,quote(address.path or '/'),check,'text/html')
    parser = Paragraphs()
    parser.feed(body.decode('utf-8'))
    parser.close()
    check()
    return '\n'.join(parser.rows[:2])


def article(engine,key,url,check):
    body = read_article(url,check)
    if not body:
        return 'Не нашла доступных абзацев. Содержимое страницы не подтверждено.'
    remember_sources(engine,key,'',(url,),(body,))
    return 'Фрагменты страницы\n'+body+'\n'+url
