"""Public sources only. No browser cookies, model-generated queries or automatic redirects."""
import ipaddress
from pathlib import Path
import os
import uuid
from dataclasses import dataclass,field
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


class Redirect(ValueError):
    def __init__(self,location):
        self.location=location
        super().__init__('Источник требует перехода на другую страницу.')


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
            if response.status in (301,302,303,307,308) and mime=='text/html':
                raise Redirect(response.getheader('Location',''))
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


@dataclass
class Selection:
    result_set_id: str = field(default_factory=lambda:uuid.uuid4().hex)
    active: bool = True
    position: int | None = None
    page: str = ''
    homepage: str = ''


from .applications import BROWSERS,normalize,flatpak_browser

def request_text(text):
    # A final punctuation mark may belong to a URL, including its path.
    return text.strip() if 'https://' in text.casefold() else text.strip(' .!?')


def navigation(text):
    """Match the whole request. One URL delivery also starts the requested browser."""
    text=re.sub(r',?\s+пожалуйста[.!?]*$','',text.strip(),flags=re.I)
    verb = r'(?:открой|запусти|(?:можешь|можно) открыть)'
    m=re.fullmatch(r'(?:луна,? )?(?:пожалуйста,? )?'+verb+
                   r' (?:мне )?(?:([\w -]{2,24}) и (?:там )?(?:открой )?)?(?:сайт |ссылку )?'
                   r'(википедию|википедия|wikipedia|soundcloud|саундклауд|https://\S+)(?: в (?:браузере )?([\w -]{2,24}))?'
                   r'(?:,? пожалуйста)?',request_text(text),re.I)
    if not m or (m[1] and m[3]):
        return
    name = normalize(m[1] or m[3] or '')
    if name and name not in BROWSERS:
        return
    if m[2].casefold() in ('soundcloud','саундклауд'):
        return 'https://soundcloud.com/',BROWSERS.get(name)
    return (m[2] if '://' in m[2] else 'https://ru.wikipedia.org/', BROWSERS.get(name))


def active_urls(record):
    return record[2] if record and record[4].active and time.monotonic()-record[0]<=900 else ()


class Delivered(str):
    """The OS accepted the URL. This is not a page load receipt."""


def remember_sources(engine,key,topic,urls,excerpts=()):
    now = time.monotonic()
    for old,data in tuple(engine.web_sources.items()):
        if now-data[0]>900:
            engine.web_sources.pop(old,None)
    if len(engine.web_sources)>=16:
        engine.web_sources.pop(next(iter(engine.web_sources)))
    engine.web_sources[key] = now,topic,tuple(urls),tuple(excerpts),Selection()
    engine.outcome='ok'


def answer(engine,key,text,progress,cancelled):
    q = request_text(text)
    previous=engine.web_sources.get(key)
    if q.casefold()=='вкладки проверены' and isinstance(key,tuple) and len(key)==3:
        from .task_state import Checkpoint,UNKNOWN
        state=Checkpoint(engine,key[1],'browser_delivery')
        if any(s['outcome']==UNKNOWN for s in state.data.get('steps',())):
            state.save('acknowledged')
            return 'Сверка отмечена. Адрес повторно не передавала.'
        return 'Нет незавершённых передач.'
    go=re.fullmatch(r'(?:луна,? )?(?:какая (?:сейчас )?|найди )стабильн(?:ая версия|ую версию) go',q,re.I)
    cpp=re.fullmatch(r'(?:луна,? )?найди и открой сайт (?:по|про) [cс]\+\+ для новичка',q,re.I)
    if previous and (go or cpp or re.match(r'^(?:луна,? )?(?:найди|поищи|новая тема|сменим тему|теперь про|а теперь про|загугли)\b',q,re.I)):
        previous[4].active=False
    target = navigation(text)
    from .releases import intent,discover
    product=None if go or target else intent(q)
    if previous and re.search(r'\b(?:верси[яю]|новости)\b',q,re.I):
        previous[4].active=False
    if product and product[0]!='home' and previous:
        previous[4].active=False
    restore = re.fullmatch(r'вернись к теме (.{2,100})',q,re.I)
    multi = re.fullmatch(r'(?:в браузере )?найди(?: пять источников (?:по теме|про))?[,]? (.+?), изучи (?:хотя бы )?пять сайтов',q,re.I)
    docs = re.fullmatch(r'найди (?:документацию|документацию по) ([а-яёa-z0-9 -]{2,45})',q,re.I)
    match = multi or docs or REQUEST.fullmatch(q)
    firefox = re.fullmatch(r'(?:найди (?:последнюю )?стабильную версию firefox(?:,? укажи дату и официальный источник)?|когда вышла последняя версия firefox)',q,re.I)
    direct = re.fullmatch(r'(прочитай|открой|перескажи)(?: сайт| ссылку)? (https://[^ ]+)',q,re.I)
    follow = re.fullmatch(r'(?:а )?(?:теперь только про|что тогда было в) ([а-яё -]{3,48})',q,re.I)
    opening = re.fullmatch(r'открой (первый|второй|третий|четвертый|четвёртый|пятый|шестой|седьмой|восьмой|девятый|десятый)(?: источник| результат)?',q,re.I)
    pair = re.fullmatch(r'сравни(?: сведения из)?(?: статьи| две статьи)? (https://\S+) (?:и |с )?(https://\S+)',q,re.I)
    again = re.fullmatch(r'сравни(?: сведения из)? (?:этих двух статей|эти статьи|первые два источника|источники)',q,re.I)
    if firefox:
        product=None
    if not any((product,go,cpp,target,restore,match,firefox,direct,follow,opening,pair,again)):
        return
    engine.outcome='unavailable'
    previous = engine.web_sources.get(key)
    active = previous and previous[4].active
    if previous and (match or firefox or follow or direct or pair or target):
        previous[4].active=False
    policy = mode(engine.access)
    generation=getattr(engine.access,'generation',0)
    decision=getattr(engine.access,'decision',None)
    def allowed(category,app='*',consume=False):
        return not decision or decision(category,app,task=getattr(engine,'request_id',''),consume=consume) is not False
    if not allowed('network'):
        return 'Доступ к сети запрещён в матрице прав.'
    if product and policy not in ('ask','auto') and product[0]=='version':
        return 'Нет доступа к сети. Актуальность версии не проверена.'
    if policy not in ('ask','auto') or re.search('без интернета|локально|не открывай сайт',q,re.I):
        return 'У меня нет доступа к сети для этого запроса.'
    if product and product[0]!='version' and engine.access.preset in ('deny','read'):
        return 'Открытие браузера запрещено в настройках доступа.'
    if product and policy=='ask' and product[0]=='version' and not re.match('узнай|найди|проверь',q,re.I):
        engine.outcome='waiting'
        return 'Для проверки в сети скажи «Узнай последнюю стабильную версию '+product[1]+'».'
    if go and policy!='auto' and not re.search('найди',q,re.I):
        engine.outcome='waiting'
        return 'Для проверки на go.dev скажи «Найди стабильную версию Go».'
    if firefox and policy!='auto' and not q.lower().startswith('найди'):
        return 'Нужны свежие данные. Скажи «Найди последнюю стабильную версию Firefox».'
    if restore:
        if previous and time.monotonic()-previous[0]<=900 and previous[1].casefold()==restore[1].casefold():
            previous[4].active=True
            engine.outcome='ok'
            return previous[1]+'\n'+'\n'.join(f'{i}. {url}' for i,url in enumerate(previous[2],1))
        return 'Нет сохранённого списка по этой теме.'
    if (cpp or target or opening or direct and direct[1].casefold()=='открой') and engine.access.preset in ('deny','read'):
        return 'Открытие браузера запрещено в настройках доступа.'
    if previous and (opening or again or follow) and not active:
        return 'Нет результатов нового поиска. Для прошлого списка скажи «Вернись к теме '+previous[1]+'».'
    if opening or follow or again:
        if not previous or time.monotonic()-previous[0]>900:
            return 'Сначала уточни тему или запроси новый список источников.'
    if again:
        engine.outcome='ok'
        return compare(previous[3],previous[2])

    topic = match[1] if match else ''
    if follow:
        if not previous[1]:
            return 'Уточни тему поиска.'
        topic = previous[1]+' '+follow[1]
    if match or follow:
        topic = re.sub(r',? (?:и объясни коротко|но не открывай браузер)$','',topic,flags=re.I)
        topic = dated_topic(topic.strip(' «»“”"'))
        if not topic:
            engine.web_sources.pop(key,None)
            return 'Что поискать в интернете?'
        if not re.fullmatch(r'[а-яёa-z0-9 -]{2,100}',topic,re.I) or PRIVATE.search(topic):
            return 'Укажи короткую публичную тему без личных данных, путей и имён файлов.'
    if docs:
        topic+=' documentation'
    endpoint = engine.access.settings().value('searxng','',type=str)
    deadline = time.monotonic()+18
    def check():
        if (cancelled() or getattr(engine.access,'generation',0)!=generation or mode(engine.access)!=policy
                or engine.access.settings().value('searxng','',type=str)!=endpoint):
            raise InterruptedError
        if time.monotonic()>deadline:
            raise TimeoutError
    def launch(url,browser=None):
        browser=browser or engine.access.settings().value('prefs/browser','') or None
        controller = getattr(getattr(engine,'desktop',None),'controller',None)
        if controller:
            from .applications import default_browser
            app=browser or default_browser() or '*'
            if not all(allowed(c,app) for c in ('browser','network','control')):
                return 'Открытие ссылки запрещено в матрице прав.'
            with controller.action('Открытие ссылки · '+(browser or 'системный браузер'),cancelled) as guard:
                guard()
                def authorize():
                    guard()
                    check()
                from .task_state import Checkpoint,UNKNOWN,SUCCESS,FAILURE
                state=None
                if isinstance(key,tuple) and len(key)==3 and isinstance(key[1],int) and isinstance(getattr(engine,'folder',None),Path):
                    state=Checkpoint(engine,key[1],'browser_delivery')
                    if state.data.get('status')!='acknowledged' and any(s['outcome']==UNKNOWN for s in state.data.get('steps',())):
                        engine.outcome='unknown'
                        return 'Прошлая передача не подтверждена. Проверь вкладки и скажи «Вкладки проверены».'
                    state.start('url')
                    state.begin('handoff',True)
                try:
                    if not all(allowed(c,app,True) for c in ('browser','network','control')):
                        raise InterruptedError
                    result=open_url(url,authorize,browser) if browser else open_url(url,authorize)
                except (InterruptedError,TimeoutError,socket.gaierror,ValueError):
                    # These exceptions come from pre-dispatch validation and DNS.
                    if state:
                        state.finish(FAILURE,'not_sent')
                    raise
                if state:
                    state.finish(SUCCESS if isinstance(result,Delivered) else FAILURE,'sent' if isinstance(result,Delivered) else 'failed')
                engine.outcome='sent' if isinstance(result,Delivered) else 'unavailable'
                return result
        engine.outcome='unavailable'
        return 'Нет доступа к управлению браузером.'
    try:
        check()
        if product:
            kind,name,browser=product
            if browser=='?':
                engine.outcome='waiting'
                return 'Какой браузер использовать? Укажи его точное название.'
            if kind=='home':
                if not active_urls(previous) or not previous[4].homepage:
                    engine.outcome='waiting'
                    return 'Нет проверенного адреса. О какой программе речь?'
                return launch(previous[4].homepage)
            if kind=='site' and name.startswith('https://'):
                return launch(name,browser)
            found=discover(name,kind=='version',check)
            check()
            if not found:
                return ('Актуальность версии не подтверждена по первоисточнику.' if kind=='version'
                        else 'Не удалось однозначно определить сайт. Укажи публичный HTTPS-адрес.')
            if kind=='site':
                return launch(found,browser)
            home,notes,report=found
            remember_sources(engine,key,name,(notes,))
            engine.web_sources[key][4].homepage=home
            return report
        if go:
            return stable_go(engine,key,check)
        if cpp:
            for url in ('https://metanit.com/cpp/tutorial/1.1.php','https://ravesli.com/urok-1-vvedenie-v-programmirovanie/'):
                final=[]
                try:
                    body=read_article(url,check,final)
                except InterruptedError:
                    raise
                except (ValueError,OSError,HTTPException):
                    continue
                if (re.search(r'[cс]\+\+',body,re.I) and len(re.findall('[а-я]',body))>150
                        and re.search('основ|введени|начал|перв|урок|представляет',body,re.I)):
                    dest=final[-1] if final else url
                    if not dest.startswith(('https://metanit.com/','https://ravesli.com/')):
                        continue
                    check()
                    remember_sources(engine,key,'C++',(dest,),(body,))
                    return launch(dest)+'\n'+dest
            return 'Не удалось подтвердить вводный материал на русском языке.'
        if target:
            return launch(*target)
        if opening:
            index = ('первый','второй','третий','четвертый','пятый','шестой','седьмой','восьмой','девятый','десятый').index(opening[1].casefold().replace('ё','е'))
            if index>=len(previous[2]):
                return 'В списке нет такого номера.'
            result=launch(previous[2][index])
            if isinstance(result,Delivered):
                previous[4].position=index+1
                previous[4].page=previous[2][index]
            return result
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
                final=[]
                texts.append(read_article(url,check,final))
                if final:
                    urls=(*urls[:i],final[0],*urls[i+1:])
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
                return launch(url)
            return article(engine,key,url,check)
        if docs and not endpoint and docs[1].casefold() in MANUALS:
            return manual(engine,key,docs[1],progress,check)
        if (docs or multi) and not endpoint:
            return general_search(engine,key,'',topic,False,progress,check)
        if endpoint:
            return general_search(engine,key,endpoint,topic,'найди ссылки' in q.casefold(),progress,check)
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
    from urllib.parse import parse_qsl,unquote
    if not isinstance(url,str) or len(url)>4096 or not re.fullmatch(
            r'https://[a-z0-9.-]{3,180}(?:/[\w./~%+!-]*)?(?:\?[\w=&%+.-]+)?(?:#[\w.-]*)?',url):
        return False
    if re.search(r'%(?![a-fA-F0-9]{2})',url) or re.search(r'[\x00-\x20\\@]',unquote(url.split('?')[0])):
        return False
    if '%25' in url or re.search(r'[a-zA-Z0-9_]{32,}',unquote(url)):
        return False
    # Browser hand-off for typed YouTube searches only. Never accept this
    # parameter on other origins or alongside tracking / redirect arguments.
    if re.fullmatch(r'https://www\.youtube\.com/results\?search_query=[\w%+.-]+',url):
        params=parse_qsl(urlsplit(url).query)
        return bool(len(params)==1 and re.fullmatch(r'[а-яёa-z0-9 .-]{2,90}',params[0][1],re.I)
                    and not PRIVATE.search(params[0][1]))
    if any(k not in ('q','page','lang','curid','id','hl') or not re.fullmatch(r'[\w .-]{1,100}',v)
           or PRIVATE.search(v) for k,v in parse_qsl(urlsplit(url).query,keep_blank_values=True)):
        return False
    host = urlsplit(url).hostname
    return bool(host and re.fullmatch(r'(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,24}',host)
                and not host.endswith(('.local','.internal','.localhost','.home','.lan')))


def open_url(url,check,browser=None):
    """Pass the URL to the system handler or one explicitly requested executable."""
    from PySide6.QtCore import QProcess
    from urllib.parse import urlsplit
    check()
    if not safe_url(url):
        return 'Нужна публичная HTTPS-ссылка без личных данных.'
    program='/usr/bin/'+(browser or 'xdg-open')
    args=[]
    if browser in BROWSERS.values() and not os.access(program,os.X_OK) and (item:=flatpak_browser(browser)):
        from .catalog import launch_args
        program,args=launch_args(item)
    if (browser and browser not in BROWSERS.values()) or not os.access(program,os.X_OK):
        return 'Обработчик не установлен · '+(browser or 'xdg-open')
    public_ip(urlsplit(url).hostname)
    check()
    ok,_ = QProcess.startDetached(program,[*args,url])
    return (Delivered('Адрес передан · '+(browser or 'xdg-open')+'. Загрузка не проверена.')
            if ok else 'Не удалось передать адрес браузеру.')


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


def read_article(url,check,final=None):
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
            elif tag in ('aside','nav','footer') and tag in self.skip:
                # A closed sidebar may contain missing navigation end tags.
                index=len(self.skip)-1-self.skip[::-1].index(tag)
                if all(t in ('aside','nav','footer') for t in self.skip[index:]):
                    del self.skip[index:]
            if tag=='p' and self.current is not None:
                line = ' '.join(''.join(self.current).split())
                if len(line)>45:
                    self.rows.append(line[:1800])
                self.current = None

        def handle_data(self,data):
            if not self.skip and self.current is not None:
                self.current.append(data)

    from urllib.parse import urljoin
    seen=set()
    for _ in range(3):
        check()
        if url in seen or not safe_url(url):
            raise ValueError('Непроверенный адрес или цикл переходов.')
        seen.add(url)
        address=urlsplit(url)
        path=quote(address.path or '/',safe='/%')
        if address.query:
            path+='?'+quote(address.query,safe='=&%+')
        try:
            body=download(address.hostname,path,check,'text/html')
            break
        except Redirect as move:
            if not move.location or any(ord(c)<33 for c in move.location):
                raise ValueError('Некорректный адрес перехода.')
            url=urljoin(url,move.location)
    else:
        raise ValueError('Слишком много переходов.')
    if final is not None:
        final.append(url)
    parser = Paragraphs()
    parser.feed(body.decode('utf-8'))
    parser.close()
    check()
    return '\n'.join(parser.rows)[:16000]


def article(engine,key,url,check):
    final=[]
    body = read_article(url,check,final)
    url=final[-1] if final else url
    if not body:
        return 'Не нашла доступных абзацев. Содержимое страницы не подтверждено.'
    remember_sources(engine,key,'',(url,),(body,))
    engine.outcome='ok'
    return 'Фрагменты страницы\n'+body[:2000]+'\n'+url


def provider_url(value):
    from urllib.parse import urlsplit
    return safe_url(value) and value.endswith('/search') and urlsplit(value).path=='/search'


# Stable entry points only. Never report a page as read until its HTML is parsed.
MANUALS={
    'python':('https://docs.python.org/3/',[
        ('','Обзор'),('tutorial/','Руководство'),('library/','Стандартная библиотека'),
        ('reference/','Справочник языка'),('howto/','Практические руководства'),
        ('faq/','Вопросы и ответы'),('glossary.html','Глоссарий')]),
    'go':('https://go.dev/',[
        ('doc/','Документация'),('doc/tutorial/getting-started','Начало работы'),
        ('ref/spec','Спецификация'),('doc/effective_go','Практика Go'),
        ('doc/faq','Вопросы и ответы'),('doc/modules/managing-dependencies','Зависимости')])
}


def manual(engine,key,topic,progress,check):
    root,entries=MANUALS[topic.casefold()]
    urls=[root+path for path,title in entries]
    titles=[title for path,title in entries]
    return read_results(engine,key,topic,False,progress,check,urls,titles,'Документация '+topic,chapters=True)


def general_search(engine,key,endpoint,topic,links,progress,check):
    """The owner chooses a provider. The response cannot change its own endpoint."""
    from urllib.parse import urlsplit
    if endpoint and not provider_url(endpoint):
        return 'Проверь адрес SearXNG в настройках интернета.'
    provider = urlsplit(endpoint or 'https://hn.algolia.com/api/v1/search')
    label = 'SearXNG' if endpoint else 'Hacker News · Algolia'
    universal=not endpoint and re.search('[а-яё]',topic,re.I)
    if universal:
        label='DuckDuckGo Lite'
    progress('','Ищу через '+label)
    check()
    path = provider.path+'?'+urlencode(dict(q=topic,language='ru',format='json',safesearch=1))
    try:
        if not endpoint:
            path = provider.path+'?'+urlencode(dict(query=topic,tags='story',hitsPerPage=35))
        results = public_results(topic,check) if universal else json.loads(download(provider.hostname,path,check,'application/json'))['results' if endpoint else 'hits']
    except (ValueError,TypeError,KeyError) as error:
        return 'Поиск '+label+' недоступен. Проверь поддержку JSON. '+(str(error) if type(error) is ValueError else '')
    if not isinstance(results,list):
        return 'Поставщик не вернул список результатов.'
    urls,titles,texts = [],[],[]
    def group(url):
        return '.'.join(urlsplit(url).hostname.split('.')[-2:])
    for row in results[:40]:
        if not isinstance(row,dict):
            continue
        url = row.get('url')
        title = row.get('title')
        if isinstance(url,str) and url.startswith('http://'):
            url='https://'+url[7:]
        if isinstance(url,str) and re.search(r'\.(?:pdf|zip|jpg|png|mp4)(?:[?#]|$)',url,re.I):
            continue
        if not (isinstance(url,str) and safe_url(url) and isinstance(title,str)) or url in urls:
            continue
        # Algolia may fall back to unrelated popular stories. Filter its
        # default results before requesting a third-party page.
        if not endpoint and not universal:
            terms=[word for word in re.findall(r'\w+',topic.casefold())
                   if len(word)>=3 and word not in ('как','что','для','или','the','and','with')]
            haystack=(title+' '+url).casefold()
            if terms and not any(word in haystack for word in terms):
                continue
        if any(group(old)==group(url) for old in urls):
            continue
        urls.append(url)
        titles.append(' '.join(title.split())[:180])
        if len(urls)==(5 if links else 10):
            break
    if not urls:
        return 'Нет подходящих публичных HTTPS-ссылок. Попробуй другую тему или настрой SearXNG.'
    return read_results(engine,key,topic,links,progress,check,urls,titles,label)


def read_results(engine,key,topic,links,progress,check,urls,titles,label,*,chapters=False):
    from urllib.parse import urlsplit
    def group(url):
        return url if chapters else '.'.join(urlsplit(url).hostname.split('.')[-2:])
    from concurrent.futures import ThreadPoolExecutor,as_completed
    def read(url):
        check()
        try:
            final=[]
            body=read_article(url,check,final)
            return body,final[-1] if final else url,True
        except InterruptedError:
            raise
        except (OSError,ValueError,HTTPException):
            check()
            return '',url,False
    found=len(urls)
    loaded=readable=0
    texts = ['']*len(urls)
    if not links:
        with ThreadPoolExecutor(max_workers=2,thread_name_prefix='LunaWeb') as pool:
            start=0
            used=set()
            while start<len(urls) and len(used)<5:
                check()
                end=min(len(urls),start+5-len(used))
                jobs = {pool.submit(read,urls[i]):i for i in range(start,end)}
                for job in as_completed(jobs):
                    i=jobs[job]
                    texts[i],urls[i],ok = job.result()
                    loaded+=int(ok)
                    readable+=int(bool(texts[i]))
                    progress('',f'Прочитано {sum(bool(t) for t in texts)} из {end}')
                for i in range(start,end):
                    domain=group(urls[i])
                    if domain in used:
                        texts[i]=''
                    elif texts[i] and (chapters or relevant(topic,texts[i])):
                        used.add(domain)
                start=end
            # Keep provider order, including failed pages that precede a backup.
            urls,titles,texts=urls[:start],titles[:start],texts[:start]
    check()
    lines = []
    terms = [t.casefold() for t in topic.split() if len(t)>2]
    for index,(title,url,body) in enumerate(zip(titles,urls,texts),1):
        paragraphs = body.splitlines()
        best = max(paragraphs,key=lambda line:sum(t in line.casefold() for t in terms),default='')
        lines.append(f'{index}. {title} · {urlsplit(url).hostname}\n'+(best[:750] or 'Не прочитано')+'\n'+url)
    if not links and not any(texts):
        return 'Страницы не прочитаны.'+(' Предыдущий список сохранён.' if key in engine.web_sources else '')
    if not links and not used:
        engine.outcome='unavailable'
        return f'{label} · Найдено {found} · Загружено {loaded} · Прочитано {readable} из {len(urls)} · Релевантно 0\n\n'+'\n\n'.join(lines)
    remember_sources(engine,key,topic,urls,texts)
    if not links and len(used)<5:
        engine.outcome='partial'
    count=0 if links else len(used)
    return f'{label} · Найдено {found} · Загружено {loaded} · Прочитано {readable} из {len(urls)} · Релевантно {count}\n\n'+'\n\n'.join(lines)


def public_results(topic,check):
    """Read public links without cookies, tracking URLs or script execution."""
    from html.parser import HTMLParser
    from urllib.parse import parse_qs,urlsplit
    rows=[]
    class Links(HTMLParser):
        active=False
        ad=False
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='tr':
                self.ad=False
            flags=' '.join((a.get(k) or '') for k in ('class','rel','aria-label','id'))
            if re.search(r'\b(?:sponsored|ads?|advertisement|реклама)\b',flags,re.I) or 'data-ad' in a:
                self.ad=True
            if tag!='a':
                return
            self.active=not self.ad and a.get('class')=='result-link'
            if self.active:
                url=a.get('href') or ''
                parts=urlsplit(url)
                if parts.hostname=='duckduckgo.com':
                    url=(parse_qs(parts.query).get('uddg',[''])[0] if parts.path=='/l/' else '')
                rows.append(dict(url=url,title=''))
        def handle_data(self,data):
            if self.active:
                rows[-1]['title']+=data
        def handle_endtag(self,tag):
            if tag=='a':
                self.active=False
            if tag=='tr':
                self.ad=False
    data=download('lite.duckduckgo.com','/lite/?'+urlencode({'q':topic}),check,'text/html')
    parser=Links()
    parser.feed(data.decode())
    parser.close()
    return rows


def relevant(topic,text):
    keys={word[:5] for word in re.findall(r'\w+',topic.casefold())
          if len(word)>=3 and word not in ('почему','для','the','как','что','когда','где','это')}
    return bool(text) and (not keys or sum(k in text.casefold() for k in keys)>=min(2,len(keys)))


def stable_go(engine,key,check):
    from datetime import date
    data=json.loads(download('go.dev','/dl/?mode=json',check,'application/json'))
    versions=[row['version'] for row in data if row.get('stable') is True
              and re.fullmatch(r'go\d+\.\d+(?:\.\d+)?',row.get('version',''))]
    if not versions:
        return 'Не удалось подтвердить стабильную версию Go.'
    latest=max(versions,key=lambda v:tuple(map(int,v[2:].split('.'))))
    check()
    url='https://go.dev/dl/'
    remember_sources(engine,key,'Go',(url,))
    return f'Go {latest[2:]} · проверено {date.today().isoformat()}\n{url}'
