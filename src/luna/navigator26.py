"""Chat-scoped browser references. Only observed HTTPS destinations become successes."""
from contextlib import contextmanager
from http.client import HTTPException
import re
from time import monotonic
from urllib.parse import urlsplit,urlencode

from . import applications as apps, browser, web

MUSIC = {('soundcloud','likes'): 'https://soundcloud.com/you/likes',
         ('vk','music'): 'https://vk.ru/audio'}
YOUTUBE = 'https://www.youtube.com/'
SEARCH = re.compile(r'(?:в браузере )?(?:найди|поищи|загугли) (?:в (?:сети|интернете|браузере) )?'
                    r'(.{2,90}?)(?:,? (?:и|затем|потом) |, )'
                    r'(?:(?:перейди|зайди|пройди) (?:по |на )?|открой )'
                    r'(?:перв(?:ой|ую|ый)|1-?(?:й|ю)) (?:ссылк[уе]|результат|сайт)')
MEDIA = {'следующий трек':'nextTrack','останови музыку':'mediaPause','следующая песня':'nextTrack','потише':'lower','сделай потише':'lower','погромче':'raise',
         'тише':'lower','сделай тише':'lower','громче':'raise','сделай громче':'raise',
         'поставь музыку на паузу':'mediaPause','продолжи музыку':'mediaPlay',
         'сделай погромче':'raise','поставь на паузу':'mediaPause',
         'поставь видео на паузу':'mediaPause','продолжи воспроизведение':'mediaPlay'}
MESSAGES = {
    'offline':'Нет связи с расширением Luna Astra. Подключи локальный хост и расширение в Firefox.',
    'idle':'В разрешённой вкладке YouTube сейчас нет воспроизводимого видео. Другие плееры не трогала.',
    'unsafeField':'Нужно одно видимое пустое поле с такой подписью. Ничего не вводила.',
    'protected':'Не закрываю вкладку с возможными несохранёнными данными, закреплённую или последнюю вкладку.',
    'noresults':'Нет подтверждённых обычных роликов по этой теме. Проверь результаты на странице.',
    'noqueue':'Не удалось проверить следующую запись этой коллекции. Повтора не было.',
    'permission':'Нажми значок Luna Astra на нужной вкладке Firefox и скажи «Продолжи».',
    'login':'Нужен вход или проверка сайта. Заверши её самостоятельно, разреши вкладку и скажи «Продолжи».',
    'empty':'Коллекция пуста. Другой источник не включала.',
    'loading':'Страница загружается. После загрузки разреши вкладку и скажи «Продолжи».',
    'mismatch':'Итоговый адрес отличается от ожидаемого. Проверь переход вручную.',
    'changed':'Вкладка, окно или разрешение изменились. Укажи цель заново.',
    'missing':'Не вижу подходящего обычного видео на этой странице.',
    'unverified':'Не удалось проверить состояние плеера. Повтора не было.',
    'unavailable':'Не удалось проверить страницу или плеер. Проверь загрузку сайта и доступ к вкладке.'
}


def _reply(e,status,message):
    e.outcome=status
    return message


def _failed(e,response):
    code=response.get('state')
    if code=='offline':
        return _reply(e,'waiting',browser.connection_hint())
    return _reply(e,'waiting' if code in ('permission','login','loading','offline') else 'unavailable',
                  MESSAGES.get(code,MESSAGES['unavailable']))


def _app(target):
    return next((k for k,v in apps.FLATPAK.items() if target=='desktop:'+v),target)


def _preferred(e):
    return apps.browser_key(e.access.settings().value('prefs/browser','')) or _app(apps.default_browser())


def _choices(e,state,exclude=None):
    options=[k for k in apps.FLATPAK if k!=exclude and (apps.installed(k) or apps.flatpak_browser(k))]
    state['browser_options']=tuple(options)
    if not options:
        return _reply(e,'unavailable','Доступный браузер не найден. Проверь обработчик HTTPS в KDE.')
    return _reply(e,'waiting','Какой браузер открыть? '+', '.join(options))


def _launch(e,text,target,state,cancelled,progress):
    from .executive import Request, Plan, execute, resolve
    key=_app(target)
    if key not in apps.FLATPAK:
        return _choices(e,state)
    request=Request(e.request_id,state['chat_id'],e.folder,text,(),e.access.preset)
    # Reuse the same durable checkpoint as every other application launch.
    app=resolve(key)
    if app in (None,'?'):
        return _reply(e,'waiting','Не удалось однозначно определить браузер. Укажи установленный браузер.')
    result,_=execute(e,request,Plan('launch',(app,)),cancelled,progress)
    if e.outcome=='ok':
        if state.get('browser')!=key:
            for field in ('tab','previous_tab','visit','last_url'):
                state.pop(field,None)
        state['browser']=key
        state.pop('browser_options',None)
    return result


def first_result(topic,rows):
    """Single brand or explicit host. A similar subdomain/title is insufficient."""
    letters=dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
                     'a b v g d e e zh z i y k l m n o p r s t u f h ts ch sh sch - y - e yu ya'.split()))
    name=''.join(letters.get(c,c) for c in topic.casefold()).replace(' ','')
    from .goals26 import services
    known=services().get(topic.casefold())
    if known:
        name=urlsplit(known).hostname.removeprefix('www.')
    skipped=False
    selected=None
    for row in rows:
        url=row.get('url','')
        if any(row.get(k) for k in ('ad','sponsored','advertisement')):
            continue
        if not web.safe_url(url):
            skipped=True
            continue
        u=urlsplit(url)
        host=u.hostname.removeprefix('www.')
        # Only a home page. Never convert a request for a link into a file,
        # state-changing endpoint, tracking redirect or arbitrary URI scheme.
        if name=='vk.ru' and host in ('vk.com','vk.ru') and known:
            # Both host names belong to this service. Keep the actual first
            # result, never synthesize an address or accept an arbitrary path.
            if u.path in ('','/') and not u.query and not u.fragment:
                return 'https://'+u.hostname+'/',skipped
            skipped=True
            continue
        if (u.path not in ('','/') or u.query or u.fragment or
            not (host==name if '.' in name else host.count('.')==1 and
                 host.split('.')[0]==name and host.split('.')[1] in ('com','org','net','ru','io','dev','edu'))):
            skipped=True
            continue
        if selected and selected[0]!=host:
            return None,True
        if not selected:
            selected=host,'https://'+u.hostname+'/',skipped
    return selected[1:] if selected else (None,skipped)


# A channel qualifier can precede the verb, the object, or follow the topic.
CHANNEL=r'(?:на|в) (?:youtube|ют[ую]б[еа]?)'
VIDEO_QUERY=re.compile(r'(?:(?:найди|поищи|отыщи|покажи)(?: мне)? (?:видео|видеоролик|ролик[и]?)|'
                       r'хочу посмотреть (?:что-нибудь|видео|ролик)) (?:про |о |об |на тему )?(.+)')
VIDEO_PAUSE=re.compile(r'(?:поставь (?:видео |ролик )?на паузу|приостанови (?:видео|ролик)|пауза)')
FIRST_LINK=re.compile(r'(?:открой|зайди|перейди|пройди) (?:(?:в|на|во) )?(?:сайт )?'
                      r'([а-яa-z0-9 .-]{2,64}?) (?:по |через )(?:первую ссылку|первой ссылке|первый результат)')
PLAYER_LEVEL=re.compile(r'(?:сделай|установи|поставь) громкость (?:плеера|видео) (?:на )?'
                        r'(100|[1-9]?[0-9]) ?(?:%|процент(?:ов|а)?)')
RESULTS=YOUTUBE+'results?'


def site_action(q):
    base,count=re.subn(r'(?<!\S)'+CHANNEL+r'(?= |$)','',q)
    base=' '.join(base.split())
    if count>1:
        return
    if count and not base:
        return ('clarify','')
    if count and VIDEO_PAUSE.fullmatch(base):
        return ('pause','')
    if m:=VIDEO_QUERY.fullmatch(base):
        return ('search' if count else 'topic',m[1])


def _video_request(session,action,bound=None):
    e,state=session.e,session.state
    kind,topic=action
    if kind=='pause':
        if session.app!='firefox':
            return _reply(e,'unavailable','Для управления видео нужен доступ к вкладке в выбранном браузере. Подключение доступно в Firefox.')
        # Only the currently granted YouTube tab is eligible. A different
        # active MPRIS source, even one in Firefox, cannot be a fallback.
        with session.permit('Пауза на разрешённой вкладке YouTube',media=True):
            obs=session.rpc('youtubePlayer')
            if bound and obs.get('ref')!=bound:
                return _failed(e,{'state':'changed'})
            if obs.get('state') in ('permission','loading') and obs.get('ref'):
                state['media_wait']=('youtubePlayer',None,obs['ref'],session.generation,monotonic()+120)
            if obs.get('state')!='video' or not re.fullmatch(r'[A-Za-z0-9_-]{11}',obs.get('id','')) or not obs.get('ref'):
                return _failed(e,obs)
            target=obs['ref'],YOUTUBE+'watch?v='+obs['id']
        return session.media('mediaPause',target=target)
    if kind=='clarify':
        prior=state.get('video_query')
        if not prior or monotonic()>prior[1]:
            return _reply(e,'waiting','Что найти в YouTube?')
        topic=prior[0]
    else:
        state.pop('video_query',None)
    url=RESULTS+urlencode({'search_query':topic})
    if not web.safe_url(url) or re.search(r'\b(?:не|нет|стоп|если|кроме|или|потом|затем|открой|удали|отправь|включи|запусти|скачай|сделай)\b',topic):
        return _reply(e,'waiting','Укажи одну публичную тему видео без личных данных и дополнительных команд.')
    state['video_query']=(topic,monotonic()+300)
    current=state.get('visit') or state.get('last_url','')
    if kind=='topic' and not current.startswith(YOUTUBE):
        return _reply(e,'waiting','Где искать видео по этой теме — в YouTube или в локальной папке?')
    if not session.app:
        return _choices(e,state)
    if state.get('last_url')==url and state.get('tab') and not state.get('visit'):
        with session.permit('Проверить вкладку с результатами YouTube'):
            return session.verify(url)
    with session.permit('Поиск видео в YouTube · '+topic,network=True):
        return session.visit(url)


def _tabs(session,close):
    e,state=session.e,session.state
    if session.app!='firefox':
        return _reply(e,'unavailable','Доступ к вкладкам выбранного браузера не подключён. Поддерживается Firefox.')
    if close:
        # Never close a tab from a remembered title alone. Check current
        # grant, exact origin, session and document again after confirmation.
        with session.permit('Проверить активную вкладку YouTube'):
            obs=session.rpc('youtubeTab')
            if obs.get('state')!='closable' or not obs.get('ref') or type(obs.get('epoch')) is not int:
                return _failed(e,obs)
        with session.permit('Закрыть активную вкладку YouTube в Firefox',confirm=True):
            e.effect_requested=True
            r=session.rpc('closeYoutube',ref=obs['ref'],epoch=obs['epoch'])
            if r.get('state')!='closed':
                return _failed(e,r)
            if state.get('tab')==obs['ref']:
                for key in ('tab','last_url','visit'):
                    state.pop(key,None)
            if state.get('previous_tab')==obs['ref']:
                state.pop('previous_tab')
            if state.get('media_ref') and state['media_ref'][0]==obs['ref']:
                for key in ('media_ref','paused_media','media_wait'):
                    state.pop(key,None)
            return _reply(e,'ok','Вкладка YouTube закрыта. Остальные вкладки сохранены.')
    with session.permit('Список вкладок текущего окна Firefox'):
        r=session.rpc('tabList')
    if r.get('state')!='tabs' or not r.get('tabs'):
        return _failed(e,r)
    lines=[]
    for i,tab in enumerate(r['tabs'][:60],1):
        title=tab.get('title','') if tab.get('active') else ''
        title=' '.join(title.split())[:100]
        if web.PRIVATE.search(title) or re.search(r'[@:/]|[\w-]{25}',title):
            title=''
        lines.append(f'{i}. '+(title or 'заголовок недоступен')+(' · активная' if tab.get('active') else ''))
    return _reply(e,'ok','Вкладки Firefox · текущее окно. Заголовок виден только с разрешения.\n'+'\n'.join(lines))


class Session:
    def __init__(self,e,state,cancelled,progress):
        self.e=e
        self.state=state
        self.app=state.get('browser') or _preferred(e)
        self.cancelled=cancelled
        self.progress=progress
        self.policy=web.mode(e.access)
        self.generation=e.access.generation
        self.deadline=monotonic()+18
        self.guard=None

    def check(self):
        if self.guard:
            self.guard()
        if (self.cancelled() or web.mode(self.e.access)!=self.policy or
                self.e.access.generation!=self.generation):
            raise InterruptedError
        if monotonic()>self.deadline:
            raise TimeoutError

    @contextmanager
    def permit(self,description,media=False,network=False,*,confirm=False):
        categories=('browser',)+('media',)*media+('network',)*network
        self.check()
        if self.policy not in ('auto','ask'):
            raise ValueError('Доступ к браузеру отключён.')
        with self.e.desktop.controller.action(description,self.cancelled,app=self.app,
                categories=categories,confirm=confirm or network and self.policy=='ask') as guard:
            self.guard=guard
            try:
                self.check()
                yield
            finally:
                self.guard=None

    def rpc(self,op,**kw):
        self.check()
        try:
            response=browser.exchange(dict(op=op,**kw),self.cancelled)
        except InterruptedError:
            raise
        except (FileNotFoundError,ConnectionRefusedError):
            return dict(state='offline')
        except (OSError,ValueError):
            return dict(state='unavailable')
        self.check()
        return response

    def visit(self,url,collection=None):
        state=self.state
        # A previous hand-off might have succeeded even if no reply arrived.
        # Never send it again just because access or verification failed.
        pending=state.get('visit')==url
        observed={'state':'offline'}
        if self.app=='firefox':
            observed=self.rpc('observe',collection=collection)
        if observed['state']=='known':
            if not observed.get('active'):
                return _reply(self.e,'waiting','Вкладка уже есть. Выбери её в Firefox, разреши доступ и скажи «Продолжи».')
            state.update(tab=observed['ref'],visit=url)
            return self.verify(url,collection)
        if pending:
            if self.app!='firefox':
                return _reply(self.e,'sent','Адрес уже передан в '+self.app+'. Вкладку повторно не открывала. Загрузка не проверена.')
            if observed['state']=='offline':
                return _failed(self.e,observed)
            if 'tab' not in state and observed.get('ref'):
                state['tab']=observed['ref']
            return self.verify(url,collection)
        state.update(browser=self.app)
        if observed['state']=='offline':
            self.check()
            self.e.effect_requested=True
            result=web.open_url(url,self.check,self.app)
            if not isinstance(result,web.Delivered):
                return _reply(self.e,'unavailable',result)
            state.update(visit=url)
            for key in ('tab','previous_tab','last_url'):
                state.pop(key,None)
            if self.app=='firefox':
                return _reply(self.e,'waiting',result+' '+browser.connection_hint()+' Затем скажи «Продолжи».')
            return _reply(self.e,'sent',result+' Для проверки вкладок требуется интеграция Firefox.')
        if not observed.get('ref'):
            return _failed(self.e,observed)
        web.public_ip(urlsplit(url).hostname)
        self.check()
        # Replace only a previously verified YouTube landing/results page,
        # never a playing video or an unrelated user tab.
        prior=state.get('last_url','')
        reuse=(url.startswith(RESULTS) and observed.get('state')=='ready' and
               observed['ref']==state.get('tab') and (prior==YOUTUBE or prior.startswith(RESULTS)))
        state.update(visit=url)
        state.pop('tab',None)
        state.pop('last_url',None)
        self.e.effect_requested=True
        sent=self.rpc('visit',ref=observed['ref'],url=url,collection=collection,**({'reuse':prior} if reuse else {}))
        if sent.get('state')=='navigated' and reuse and sent.get('ref')==observed['ref']:
            state['tab']=sent['ref']
            return self.verify(url,collection)
        if sent['state']!='created':
            return _failed(self.e,sent)
        state.update(tab=sent['ref'],previous_tab=sent['before'])
        return self.verify(url,collection)

    def verify(self,url,collection=None):
        if not self.state.get('tab') or self.app!='firefox':
            return _reply(self.e,'unavailable','Нет подтверждённой вкладки Firefox.')
        if collection:
            self.e.effect_requested=True
        reply=self.rpc('stream' if collection else 'verify',ref=self.state['tab'],url=url,collection=collection)
        # A reloaded extension changes its session token. Rebind only a
        # read-only verification of the same URL on a newly granted tab.
        if reply.get('state')=='changed' and self.state.get('visit')==url and not collection and not url.startswith(YOUTUBE+'watch?'):
            active=self.rpc('observe')
            ref=active.get('ref') or {}
            if active.get('state')=='ready' and ref.get('session') and ref['session']!=self.state['tab'].get('session'):
                fresh=self.rpc('verify',ref=ref,url=url,collection=None)
                if fresh.get('state')=='verified':
                    self.state['tab']=ref
                    self.state.pop('previous_tab',None)
                    reply=fresh
        if reply.get('state')!=('playing' if collection else 'verified'):
            return _failed(self.e,reply)
        self.state.update(last_url=url)
        self.state.pop('visit',None)
        if collection:
            self.state.pop('paused_media',None)
            self.state['media_ref']=(self.state['tab'],url)
            return _reply(self.e,'ok','Воспроизведение подтверждено.')
        if url.startswith(RESULTS):
            if reply.get('results') is not True:
                self.state.pop('last_url',None)
                return _failed(self.e,dict(state='noresults'))
            return _reply(self.e,'ok','Проверила результаты поиска видео в YouTube.')
        return _reply(self.e,'ok','Открыла · '+urlsplit(url).hostname)

    def focus(self,previous):
        target='previous_tab' if previous else 'tab'
        ref=self.state.get(target)
        if not ref or not self.state.get('tab') or self.app!='firefox':
            return _reply(self.e,'waiting','Нет сохранённого идентификатора вкладки Firefox. Выбери её вручную.')
        with self.permit('Переключение вкладки'):
            self.e.effect_requested=True
            response=self.rpc('focus',ref=ref)
            if response.get('state')!='switched':
                return _failed(self.e,response)
            if previous:
                self.state['previous_tab'],self.state['tab']=self.state['tab'],ref
                self.state.pop('last_url',None)
                self.state.pop('visit',None)
            return _reply(self.e,'ok','Вкладка активна.')

    def media(self,op,level=None,target=None):
        ref,url=target or self.state.get('media_ref') or (self.state.get('tab'),self.state.get('last_url'))
        if not ref or not url:
            return _reply(self.e,'waiting','Уточни вкладку с плеером и разреши доступ значком Luna Astra.')
        if self.app!='firefox':
            return _reply(self.e,'unavailable','Нет доступа к плееру выбранного браузера.')
        if op=='nextTrack' and url not in MUSIC.values():
            return _reply(self.e,'waiting','Сначала выбери проверенную музыкальную коллекцию.')
        with self.permit('Плеер Firefox',media=True,network=op in ('mediaPlay','nextTrack')):
            self.e.effect_requested=True
            response=self.rpc(op,ref=ref,url=url,**({'level':level} if level is not None else {}))
            expected={'mediaPause':'paused','mediaPlay':'playing','raise':'volume','lower':'volume',
                      'setVolume':'volume','nextTrack':'advanced'}[op]
            if response.get('state')!=expected:
                if response.get('state') in ('permission','loading'):
                    self.state['media_wait']=(op,level,(ref,url),self.generation,monotonic()+120)
                return _failed(self.e,response)
            self.state['media_ref']=(ref,url)
            if expected!='volume':
                self.state['paused_media']=expected=='paused'
            return _reply(self.e,'ok',{'volume':'Громкость плеера изменена.','playing':'Воспроизведение подтверждено.',
                                       'advanced':'Следующий трек воспроизводится.','paused':'Пауза.'}[expected])


def music(engine,service,collection,method,state,cancelled,progress):
    if not engine.desktop or not engine.access:
        return _reply(engine,'unavailable','Для управления музыкой требуется доступ к браузеру.')
    url=MUSIC.get((service,collection))
    if not url or method!='browser':
        return _reply(engine,'unavailable','Эта коллекция или способ воспроизведения пока не поддерживается.')
    session=Session(engine,state,cancelled,progress)
    if not session.app:
        return _choices(engine,state)
    try:
        with session.permit('Музыка в браузере · '+url,media=True,network=True):
            return session.visit(url,service+'-'+collection)
    except InterruptedError:
        raise
    except (OSError,HTTPException):
        return _reply(engine,'unavailable','Не удалось соединиться с сервисом. Проверь сеть.')


def handle(engine,text,state,cancelled,progress):
    q=' '.join(text.casefold().replace('ё','е').split()).strip(' !?.')
    q=re.sub(r'^(?:(?:луна?|luna|теперь|а теперь|пожалуйста),? )+', '',q)
    q=re.sub(r',? пожалуйста$','',q)
    if not engine.access or not engine.desktop:
        return
    if match:=re.fullmatch(r'(?:выбери )?плеер (?:номер |№ ?)?([0-9]{1,2})',q):
        from .audio import player_choice
        if engine.access.decision('media',task=engine.request_id) is False:
            state.pop('player_choices',None)
            return _reply(engine,'forbidden','Управление плеером запрещено.')
        return player_choice(engine,state,int(match[1]),cancelled)
    if match:=re.fullmatch(r'(?:открой|запусти) (?:мне )?(?:браузер |через )?([\w -]+)',q):
        if match[1]=='браузер':
            return _launch(engine,text,_preferred(engine),state,cancelled,progress)
        if key:=apps.browser_key(match[1]):
            return _launch(engine,text,key,state,cancelled,progress)
        if q.startswith('открой через ') and 'другой браузер' not in q:
            return _reply(engine,'waiting','Не распознала браузер. Какой браузер использовать?')
    if 'browser_options' in state and apps.browser_key(q) in state['browser_options']:
        return _launch(engine,text,apps.browser_key(q),state,cancelled,progress)
    if re.fullmatch(r'(?:не туда,? )?(?:открой )?через другой браузер',q):
        return _choices(engine,state,state.get('browser'))
    from . import page26
    edit=page26.FILL.fullmatch(text.strip(' .!?'))
    if edit:
        return page26.fill(Session(engine,state,cancelled,progress),*edit.groups())
    if any(pattern.fullmatch(q) for pattern in (page26.LINKS,page26.FIELDS,page26.SCROLL,page26.FOLLOW)):
        try:
            return page26.handle(Session(engine,state,cancelled,progress),q)
        except InterruptedError:
            raise
        except (OSError,HTTPException):
            return _reply(engine,'unavailable','Не удалось подтвердить связь с Firefox или сайтом.')
    search=SEARCH.fullmatch(q)
    first=FIRST_LINK.fullmatch(q)
    action=site_action(q)
    level=PLAYER_LEVEL.fullmatch(q)
    tabs=re.fullmatch(r'(?:покажи|перечисли|назови) (?:все |открытые )?вкладки(?: в firefox)?',q)
    close=re.fullmatch(r'закрой (?:активную )?вкладку (?:с )?(?:ют[ую]б(?:ом)?|youtube)',q)
    from .choices26 import RESUME
    resume=q in RESUME or q in ('проверь переход','проверь ссылку')
    retry=state.pop('media_wait',None) if resume else None
    if not resume:
        state.pop('media_wait',None)
    site=re.fullmatch(r'(?:открой|запусти) (?:сайт )?(?:ютуб|youtube)',q)
    video=re.fullmatch(r'(?:включи|открой|запусти) (?:первое видео|первый ролик)',q)
    if not video and (state.get('last_url') or '').startswith(RESULTS):
        video=re.fullmatch(r'(?:включи|запусти) перв(?:ое|ый)',q)
    previous=re.fullmatch(r'(?:открой|вернись|переключись|перейди) (?:на |к )?предыдущ(?:ую|ей)(?: вкладк[уе])?',q)
    focus=re.fullmatch(r'(?:сделай (?:эту )?вкладку активной|активируй (?:эту )?вкладку)',q)
    verify='visit' in state and resume
    if q in ('продолжи','продолжай') and not verify and state.get('paused_media'):
        q='продолжи воспроизведение'
    if q in ('закрой его','закрой ее') and (state.get('media_ref') or state.get('tab')):
        return _reply(engine,'waiting','Закрыть видео, вкладку или весь браузер?')
    if not (tabs or close or first or action or level or retry or search or site or video or focus or previous or verify or q in MEDIA):
        return
    engine.outcome='unavailable'
    if cancelled():
        raise InterruptedError
    try:
        if q in MEDIA and MEDIA[q]!='nextTrack' and not any(state.get(k) for k in ('media_ref','tab','visit','last_url')):
            from .audio import control_player
            if engine.access.decision('media',task=engine.request_id) is False:
                return 'Управление плеером запрещено.'
            return control_player(engine,state,{'mediaPause':'pause','mediaPlay':'play'}.get(MEDIA[q],MEDIA[q]),cancelled)
        session=Session(engine,state,cancelled,progress)
        if retry:
            op,value,ref,generation,deadline=retry
            if generation!=session.generation or monotonic()>deadline:
                return _reply(engine,'waiting','Права изменились или ожидание истекло. Повтори команду.')
            if op=='youtubePlayer':
                return _video_request(session,('pause',''),bound=ref)
            return session.media(op,value,ref)
        if tabs or close:
            return _tabs(session,close)
        if action:
            return _video_request(session,action)
        if level:
            return session.media('setVolume',int(level[1]))
        if q in MEDIA:
            return session.media(MEDIA[q])
        if not session.app:
            return _choices(engine,state)
        if previous or focus:
            return session.focus(bool(previous))
        if verify:
            url=state['visit']
            with session.permit('Проверка вкладки Firefox'):
                response=session.verify(url) if state.get('tab') else session.visit(url)
            if engine.outcome=='ok' and url.startswith(YOUTUBE+'watch?v='):
                state['media_ref']=(state['tab'],url)
                return session.media('mediaPlay')
            return response
        if site:
            with session.permit('Открыть YouTube',network=True):
                return session.visit(YOUTUBE)
        if video:
            page=state.get('last_url','')
            if (page!=YOUTUBE and not page.startswith(RESULTS)) or 'tab' not in state or state.get('visit'):
                return _reply(engine,'waiting','Нужна проверенная вкладка YouTube с подборкой или результатами поиска. Разреши её и скажи «Проверь переход».')
            with session.permit('Первое видео YouTube',network=True,media=True):
                r=session.rpc('firstVideo',ref=state['tab'],url=page)
                if r.get('state')!='video' or not re.fullmatch(r'[\w-]{11}',r.get('id',''),re.ASCII):
                    return _failed(engine,r)
                url=YOUTUBE+'watch?v='+r['id']
                response=session.visit(url)
                if engine.outcome!='ok':
                    return response
            state['media_ref']=(state['tab'],url)
            return session.media('mediaPlay')
        topic=(first or search)[1]
        if (web.PRIVATE.search(topic) or not re.fullmatch(r'[а-яa-z0-9 .-]{2,64}',topic) or
                re.search(r'\b(?:не|нет|если|отмени|стоп|или|кроме)\b',topic)):
            return _reply(engine,'waiting','Укажи название публичного сайта без личных данных.')
        with session.permit('Поиск и переход · '+topic,network=True):
            progress('','Проверяю обычные результаты поиска')
            try:
                rows=web.public_results(topic,session.check)
            except ValueError as exc:
                if 'HTTP 202' not in str(exc):
                    raise
                return _reply(engine,'unavailable','Поисковик не вернул выдачу (HTTP 202). Ссылку не открывала. Попробуй позже или попроси открыть сайт напрямую.')
            url,skipped=first_result(topic,rows)
            if not url:
                return 'Не удалось подтвердить домен обычного результата. Укажи публичный адрес сайта.'
            session.check()
            if first:
                from .goals26 import offer,Goal
                return ('Проверила обычные результаты поиска. '+
                        offer(engine,Goal('site',urlsplit(url).hostname,session.app),state))
            result=session.visit(url)
            return ('Первый результат не подошёл по адресу. ' if skipped else '')+result
    except InterruptedError:
        raise
    except TimeoutError:
        return 'Время ожидания истекло. Результат не подтверждён.'
    except (OSError,HTTPException):
        return 'Не удалось связаться с сайтом или браузером. Проверь сеть и расширение.'
