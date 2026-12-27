"""Public product queries. Never send surrounding chat or follow cross-domain links."""
from datetime import date
from html.parser import HTMLParser
from http.client import HTTPException
import re
from urllib.parse import urljoin,urlsplit

from . import web
from .applications import browser_key

PRODUCT=r'[A-Za-z][A-Za-z-]{1,39}'
VERSION=re.compile(r'(?:(?:узнай|проверь|найди)(?:,)? )?(?:какая )?(?:сейчас )?'
    r'(?:последн(?:яя|юю) |актуальн(?:ая|ую) )?(?:стабильн(?:ая|ую) )?верси[яю] '
    r'('+PRODUCT+r')(?: и (?:что (?:в ней )?(?:изменилось|нового)|изменения))?',re.I)
SITE=re.compile(r'(?:открой|запусти) (?:браузер )?([\w -]{2,28}) и (?:там )?(?:открой|зайди|перейди) '
    r'(?:там )?(?:на )?(?:сайт )?('+PRODUCT+r'|https://\S+)',re.I)
BY_PRODUCT=re.compile(r'какая (?:сейчас )?у ('+PRODUCT+r') (?:сейчас )?(?:последняя |актуальная )?(?:стабильная )?версия',re.I)
VISIT=re.compile(r'(?:зайди на|перейди на|открой) (?:официальный )?сайт ('+PRODUCT+r')(?: в (?:браузере )?([\w -]{2,28}))?',re.I)
HOME=re.compile(r'открой (?:(?:официальный )?сайт (?:этой программы|этого приложения|этого проекта)|(?:е[её]|его) официальный сайт)',re.I)


def intent(q):
    if HOME.fullmatch(q):
        return 'home','',None
    if m:=SITE.fullmatch(q):
        app=m[1].casefold()
        return 'site',m[2],None if app=='браузер' else browser_key(app) or '?'
    if m:=VISIT.fullmatch(q):
        return 'site',m[1],(browser_key(m[2]) or '?') if m[2] else None
    if m:=VERSION.fullmatch(q) or BY_PRODUCT.fullmatch(q):
        return 'version',m[1],None


class Page(HTMLParser):
    def __init__(self,body):
        super().__init__()
        self.links=[]
        self.title=''
        self.label=None
        self.href=''
        self.feed(body)
        self.close()

    def handle_starttag(self,tag,attrs):
        if tag in ('title','a'):
            self.label=[]
            self.href=dict(attrs).get('href') or ''

    def handle_data(self,data):
        if self.label is not None:
            self.label.append(data)

    def handle_endtag(self,tag):
        if tag in ('title','a') and self.label is not None:
            label=' '.join(''.join(self.label).split())
            if tag=='title':
                self.title=label
            else:
                self.links.append((label,self.href))
            self.label=None


def plain(html):
    from html import unescape
    return ' '.join(unescape(re.sub('<[^>]*>',' ',html)).split()).replace('¶','').strip()


def stable(name,root,url,load):
    """Require an explicit current-stable marker. A version number alone proves nothing."""
    index=load(url)
    marked=[row for row in re.findall(r'<li\b[^>]*>(.*?)</li>',index,re.I|re.S)
            if re.search(r'\bcurrent stable (?:release|version)\b',plain(row),re.I)
            and not re.search(r'\b(?:lts|beta|alpha|nightly|rc)\b',plain(row),re.I)]
    if len(marked)!=1:
        return
    links=Page(marked[0]).links
    if not links:
        return
    label,href=links[0]
    m=re.fullmatch(re.escape(name)+r' (\d+\.\d+(?:\.\d+)?)',label,re.I)
    if not m:
        return
    version=m[1]
    notes=urljoin(url,href)
    raw=load(notes)
    if label.casefold() not in plain(raw).casefold():
        return
    article=raw.split('<article')[-1].split('</article>')[0]
    corrections=next((h for t,h in Page(article).links if t.lower() in
                      ('corrective releases','patch releases','maintenance releases')),None)
    if corrections:
        notes=urljoin(notes,corrections)
        raw=load(notes)
        blocks=re.split(r'<h2\b[^>]*>',raw.split('<article')[-1].split('</article>')[0],flags=re.I)
        patches=[]
        for block in blocks[1:]:
            title,_,content=block.partition('</h2>')
            match=re.fullmatch(re.escape(label)+r'\.(\d+)',plain(title),re.I)
            if match and re.search(r'\breleased on\b',plain(content)[:120],re.I):
                patches.append((int(match[1]),content))
        if not patches:
            return
        patch,article=max(patches)
        version+='.'+str(patch)
    homes=[urlsplit(h) for _,h in Page(index).links if h.startswith('https://')]
    home=next(('https://'+p.hostname+'/' for p in homes if p.hostname in (root,'www.'+root)
               and p.path in ('','/')),None)
    if not home:
        return
    return report(name,version,article,home,notes)


def report(name,version,article,home,notes):
    changes=[]
    for item in re.findall(r'<li\b[^>]*>(.*?)</li>',article,re.S|re.I):
        line=re.sub(r'\s*\(\s*#?[\da-f]+\s*\)$','',plain(item))
        if 28<=len(line)<=185 and line not in changes and not re.search(r'https?:|[<>]|www\.',line):
            changes.append(line)
    if len(changes)<2:
        return
    return home,notes,(f'{name} {version} · стабильный выпуск · проверено {date.today():%d.%m.%Y}\n'
        'Изменения из примечаний к выпуску\n'+'\n'.join('• '+s for s in changes[:3])+'\n'+notes)


def announcement(name,root,url,load):
    """Match the download heading and the dated release post on the same origin."""
    page=Page(load(url))
    download=next((urljoin(url,h) for label,h in page.links
                   if label.casefold()=='download' and '/download/' in h),None)
    if not download:
        return
    data=load(download)
    title=re.search(r'<h1\b[^>]*>(.*?)</h1>',data,re.I|re.S)
    match=title and re.fullmatch(r'Download '+re.escape(name)+r' (\d+\.\d+(?:\.\d+)?)',plain(title[1]),re.I)
    if not match or not re.search(r'\breleased on\b',plain(data),re.I):
        return
    version=match[1]
    expected=name+' '+version+' Released'
    for label,href in page.links:
        if label.casefold().startswith(expected.casefold()):
            notes=urljoin(url,href)
            raw=load(notes)
            if expected.casefold() not in Page(raw).title.casefold():
                continue
            sections=re.split(r'<h[23]\b[^>]*>\s*(?:changelog|changes|bug fixes)\s*</h[23]>',raw,flags=re.I)
            if len(sections)>1:
                return report(name,version,sections[1].split('</ul>')[0],'https://'+root+'/',notes)


def discover(name,release,check):
    if web.PRIVATE.search(name) or not re.fullmatch(PRODUCT,name):
        return
    rows=web.public_results(name+(' latest stable release notes' if release else ' official site'),check)
    domains={}
    for row in rows[:10]:
        url=row['url']
        if not web.safe_url(url) or not re.search(r'\b'+re.escape(name)+r'\b',row['title'],re.I):
            continue
        parts=urlsplit(url)
        labels=parts.hostname.split('.')
        if labels[-2]!=name.lower() or labels[-1] not in ('com','org','net','io','dev','app'):
            continue
        domains.setdefault('.'.join(labels[-2:]),set()).add(url)
    roots=[d for d,urls in domains.items() if len(urls)>=2]
    if len(roots)!=1:
        return
    root=roots[0]

    def load(url):
        check()
        p=urlsplit(url)
        if (not web.safe_url(url) or p.query or p.fragment or
            p.hostname not in (root,'www.'+root,'developer.'+root,'docs.'+root,'about.'+root)):
            raise ValueError('Недоверенная ссылка.')
        return web.download(p.hostname,p.path or '/',check,'text/html').decode()

    urls=sorted(domains[root],key=len)
    for url in urls:
        parts=urlsplit(url)
        try:
            if release:
                if 'release' in parts.path.lower():
                    if result:=stable(name,root,url,load):
                        return result
                    if 'officialrelease' in parts.path.lower() and (result:=announcement(name,root,url,load)):
                        return result
            elif (parts.hostname in (root,'www.'+root,'about.'+root) and parts.path in ('','/') and not parts.query and not parts.fragment and
                  re.search(r'\b'+re.escape(name)+r'\b',Page(load(url)).title,re.I)):
                return url
        except InterruptedError:
            raise
        except (ValueError,OSError,HTTPException):
            continue
