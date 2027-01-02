"""Operations limited to a Firefox activeTab granted by the user."""
from dataclasses import dataclass
import re
from time import monotonic
from urllib.parse import urlsplit

from . import web

LINKS=re.compile(r'(?:покажи|перечисли|назови|найди)(?: мне)?(?: обычные| доступные)? ссылки'
                 r'(?: на (?:этой )?странице| в (?:этой |активной )?вкладке| в firefox)?')
FIELDS=re.compile(r'(?:(?:покажи|перечисли|назови|какие)(?: здесь| тут)? поля'
                  r'(?: (?:у |в |этой )?форм[ыае]| на странице)|что (?:нужно )?заполнить в (?:этой )?форме)')
SCROLL=re.compile(r'(?:прокрути|пролистай|листай)(?: страницу| вкладку| в браузере| в firefox)?'
                  r' (вниз|вверх)(?: на (?:экран|страницу))?')
FOLLOW=re.compile(r'(?:(?:открой|покажи) |(?:перейди|зайди) по )'
                  r'([а-я]+|\d{1,2}(?:-?(?:ю|й))?) (?:из (?:этих )?ссылок|ссылку|ссылке)(?: на странице)?')
ORDINALS=('перв','втор','трет','четверт','пят','шест','седьм','восьм','девят','десят')
FIELD_NAMES={'text':'текст','search':'поиск','textarea':'длинный текст','checkbox':'флажок',
             'radio':'выбор','select-one':'список'}


@dataclass(frozen=True)
class Snapshot:
    ref: dict
    revision: str
    epoch: int
    generation: int
    expires: float
    urls: tuple[str,...]


def rank(word):
    for i,stem in enumerate(ORDINALS,1):
        if word in (stem+'ую',stem+'ой',stem+'ью',stem+'ьей'):
            return i
    if number:=re.fullmatch(r'(\d+)(?:-?(?:ю|й))?',word):
        return int(number[1])


def safe_link(url):
    # The extension additionally checks origin, visibility, document identity,
    # grant epoch and that this URL is still an ordinary anchor at dispatch.
    if not web.safe_url(url) or len(url)>250:
        return False
    parts=urlsplit(url)
    return (not parts.query and not parts.fragment and
            bool(re.fullmatch(r'/[a-zA-Z0-9_/-]*(?:\.html?)?',parts.path)) and
            not re.search(r'logout|login|sign.?out|disconnect|checkout|payment|subscribe|remove|confirm|delete|'
                          r'send|upload|download|auth|token|secret|account|reset|password|settings|profile|mail|'
                          r'private|admin|[a-z0-9]{24}|[0-9]{5}',parts.path,re.I))


def snapshot(r,generation):
    ref,revision,epoch=r.get('ref'),r.get('revision'),r.get('epoch')
    if not (isinstance(ref,dict) and type(ref.get('tab')) is int and type(ref.get('window')) is int and
            isinstance(ref.get('session'),str) and ref['session'] and isinstance(revision,str) and revision and
            type(epoch) is int and isinstance(r.get('links'),list)):
        return None
    urls=tuple(dict.fromkeys(u for u in r['links'][:10] if safe_link(u)))
    return Snapshot(dict(ref),revision,epoch,generation,monotonic()+120,urls)


def fields(response):
    out=[]
    rows=response.get('fields')
    if isinstance(rows,list):
        for row in rows[:15]:
            if not isinstance(row,dict):
                continue
            label=row.get('label')
            kind=FIELD_NAMES.get(row.get('kind')) if isinstance(row.get('kind'),str) else None
            if (kind and isinstance(label,str) and re.fullmatch(r'[a-zа-яё ()*-]{1,64}',label,re.I)
                    and not re.search('парол|секрет|password|token|key|код входа',label,re.I)):
                out.append(f'{label} · {kind}'+(' · обязательно' if row.get('required') is True else ''))
    return out


def handle(session,q):
    from .navigator26 import _reply,_failed
    e,state=session.e,session.state
    show=LINKS.fullmatch(q)
    form=FIELDS.fullmatch(q)
    scroll=SCROLL.fullmatch(q)
    link=FOLLOW.fullmatch(q)
    if not (show or form or scroll or link):
        return
    e.outcome='unavailable'
    if session.app!='firefox':
        return 'Для проверки страницы нужен Firefox с расширением Luna Astra. Укажи браузер явно.'
    if link:
        record=state.get('shown_links')
        position=rank(link[1])
        if not record or monotonic()>record.expires or session.generation!=record.generation:
            state.pop('shown_links',None)
            return _reply(e,'waiting','Нужен свежий список. Скажи «Покажи ссылки на странице».')
        if not position or position>len(record.urls):
            return _reply(e,'waiting','Какой номер из показанных ссылок открыть?')
        url=record.urls[position-1]
        with session.permit('Открыть ссылку в новой вкладке Firefox · '+url,network=True,confirm=True):
            session.check()
            web.public_ip(urlsplit(url).hostname)
            session.check()
            state.pop('shown_links',None)
            e.effect_requested=True
            r=session.rpc('followLink',url=url,ref=record.ref,revision=record.revision,epoch=record.epoch)
            if r.get('state')!='created':
                return _failed(e,r)
            if r.get('before')!=record.ref or not r.get('ref'):
                return _reply(e,'unknown','Проверь открытые вкладки. Повторять переход не буду.')
            state.update(tab=r['ref'],previous_tab=record.ref,browser='firefox',visit=url)
            state.pop('last_url',None)
            return session.verify(url)
    if scroll:
        with session.permit('Прокрутить страницу Firefox '+scroll[1]):
            e.effect_requested=True
            r=session.rpc('pageDown' if scroll[1]=='вниз' else 'pageUp')
        if r.get('state')=='stationary':
            return 'Страница не сдвинулась. Возможно, достигнута граница прокрутки.'
        if r.get('state')!='scrolled':
            return _failed(e,r)
        return _reply(e,'ok','Прокрутила страницу '+scroll[1]+'.')
    if show:
        state.pop('shown_links',None)
    with session.permit('Ссылки на странице Firefox' if show else 'Названия полей формы Firefox'):
        r=session.rpc('pageLinks' if show else 'formLabels')
    if form:
        if r.get('state')!='fields':
            return _failed(e,r)
        labels=fields(r)
        if not labels:
            return 'Нет доступных подписей полей. Значения и пароли не читаю.'
        return _reply(e,'ok','Поля страницы Firefox\n'+'\n'.join(labels)+
                      '\nДля пустого поля скажи «Заполни поле «Название» текстом «Пример» на странице». Значения не читала.')
    if r.get('state')!='links':
        return _failed(e,r)
    record=snapshot(r,session.generation)
    if not record or not record.urls:
        return 'Нет проверяемых обычных ссылок на страницы того же сайта.'
    state['shown_links']=record
    return _reply(e,'ok','Ссылки внутри сайта\n'+'\n'.join(f'{i}. {url}' for i,url in enumerate(record.urls,1))+
                  '\nДля перехода скажи «Открой вторую ссылку» с нужным номером.')


FILL=re.compile(r'заполни поле «([^«»\r\n]{2,56})» (?:текстом )?«([^«»\r\n]{1,160})»'
                r' (?:на (?:этой )?странице|в firefox|во вкладке)',re.I)


def fill(session,label,value):
    """Confirm an exact public origin, visible label and literal before writing."""
    from .atspi26 import safe_field
    from .fields26 import SECRET
    from .navigator26 import _reply,_failed
    e=session.e
    if session.app!='firefox':
        return _reply(e,'unavailable','Для заполнения страницы требуется Firefox с расширением.')
    if (not safe_field(label) or SECRET.search(value) or web.PRIVATE.search(value) or
            not value.strip() or not re.fullmatch(r'[а-яёa-z0-9 .,!()?\-]+',value,re.I)):
        return _reply(e,'forbidden','Для этого поля или текста используй ручной ввод. Пароли и коды в чат не присылай.')
    with session.permit('Сверить название и доступность поля Firefox'):
        probe=session.rpc('probeField',label=label)
    if probe.get('state')!='emptyField':
        return _failed(e,probe)
    origin=probe.get('origin')
    if (not isinstance(origin,str) or not web.safe_url(origin+'/') or urlsplit(origin).path or
            not probe.get('ref') or type(probe.get('epoch')) is not int or
            not isinstance(probe.get('revision'),str) or not probe['revision']):
        return _reply(e,'unavailable','Не удалось подтвердить адрес или поле.')
    details=f'Ввести «{value}» в пустое поле «{label}» на {origin}. Сайт может сразу получить текст. Без отправки формы.'
    with session.permit(details,network=True,confirm=True):
        session.check()
        e.effect_requested=True
        e.outcome='unknown'
        r=session.rpc('fillField',ref=probe['ref'],epoch=probe['epoch'],revision=probe['revision'],
                      origin=origin,label=label,value=value)
    if r.get('state')!='filled' or r.get('ref')!=probe['ref']:
        return _reply(e,'unknown','Не удалось подтвердить текст в поле. Проверь его вручную. Повтора не будет.')
    return _reply(e,'ok',f'В поле «{label}» проверила точный текст. Кнопку отправки не нажимала.')
