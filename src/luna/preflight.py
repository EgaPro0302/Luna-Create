"""Conservative edits of launch requests before any router runs."""
import re
from dataclasses import dataclass
from .applications import CATALOG

from .executive import ALIASES, normalize

_ACTION = r'(?:открой|запусти|open|launch|(?:можешь|можно) (?:мне )?(?:открыть|запустить))'
_PREFIX = re.compile(r'^(?:(?:луна?|luna|привет|пожалуйста)[!,]? )*'+_ACTION+r'(?:,? пожалуйста,?)? (?:мне )?(?:приложение )?',re.I)
_NEG = r"(?:не (?:открывай|запускай|открыть|запустить)|(?:do not|don['’]t) (?:open|launch))"
_EDIT = re.compile(r'(?<![,; ])[,; ]+(?:ой[, ]+)?(?:(?:хотя[, ]+)?нет[, ]+лучше|лучше|нет|точнее|вернее|вместо этого)[, ]+(?:только )?',re.I)
_ALIASES = {normalize(alias): key for key, names in ALIASES.items() for alias in names}
_ALIASES.update({'code':'code',normalize('фаре фокс'):'firefox'})


_ALIASES.update({normalize(n):k for k,names in CATALOG.items() for n in names})


def _app(name):
    return _ALIASES.get(normalize(name.strip(' !?.')))


def prepare(text: str) -> str | None:
    """Return a single safe request or abstain on conflicting launch constraints."""
    q = ' '.join(text.split())
    if re.match(r'^(?:[«“"‘\x27\x60]\s*'+_ACTION+r'\b|(?:как|how to) (?:мне )?(?:открыть|запустить|open|launch)\b)',q,re.I):
        return None
    prefix = _PREFIX.match(q)
    if not prefix:
        return text
    body = q[prefix.end():].rstrip(' !?.')
    if re.match(r'^проект ',body,re.I) and not re.search(_NEG,body,re.I):
        return text
    if re.search(r'\b(?:стоп|stop|отмена|отмени|не надо|передумал[а]?|не нужно)\b',body,re.I):
        return None
    # Keep the original request intact unless an entire clause is understood.
    correction = re.fullmatch(r'не (.+?),? а (.+)',body,re.I)
    edits = _EDIT.split(body)
    if correction or len(edits)>1:
        previous, target = correction.groups() if correction else (edits[0],edits[-1])
        target = re.sub('^'+_ACTION+' ','',target,flags=re.I)
        if (target.casefold() in ('браузер','код') or len(edits)>2 or re.search(r'\b(?:не|если|кроме|или|not|if)\b',previous+' '+target,re.I)
                or not re.fullmatch(r'[\w +()-]{1,96}',target)
                or not re.fullmatch(r'[\w +()-]{1,96}',previous)):
            return None
        body = target
    elif re.search(r"\b(?:не|нет|кроме|not|don['’]t|ой)\b",body,re.I):
        veto = re.fullmatch(r'(.+?)(?:, ?| )(?:(?:и|но|and|but) )?'+_NEG+r' (.+)',body,re.I)
        if not veto or not _app(veto[1]) or not _app(veto[2]) or _app(veto[1])==_app(veto[2]):
            return None
        body = veto[1]
    elif _app(body) not in ('code','firefox'):
        return re.sub(r',? только если есть оба[.!?]*$',', только если есть обе',text,flags=re.I)
    if body.casefold()=='code':
        body = 'VS Code'
    elif normalize(body)==normalize('фаре фокс'):
        body = 'Firefox'
    return q[:prefix.end()]+body


@dataclass(frozen=True)
class Command:
    original: str
    task: str
    kind: str
    text: str | None
    verb: str = ''
    target: str = ''
    rank: int | None = None
    order: str = ''
    extension: str = ''
    condition: str = ''
    forbidden: tuple = ()
    correction: str = ''
    missing: str = ''


def command(raw,task):
    from .desk_query import parse
    from .selection import position
    from .executive import CONDITION
    q=re.sub(r'^(?:луна|luna)[,!]?\s+','',raw.strip(),flags=re.I)
    # Vocatives and fillers are syntax only outside literal operands.
    if not re.search(r'[/:«»"\n]',q):
        q=re.sub(r',\s*(?:луна|luna|пожалуйста)(?:,|(?=[.!?]*$))', '', q, flags=re.I)
        q=re.sub(r'^(?:пожалуйста|луна|luna),?\s+', '', q,flags=re.I)
    indirect=re.fullmatch(r'(?:мне бы|хочу|можно мне|мне надо) (?:сейчас )?'
        r'(?:(?:редактор(?: кода)?|приложение|программу|браузер) )?'
        r'(?:открыть|запустить)(?:,? (?:ну )?т(?:от|у|о),? котор(?:ый|ая|ое))? (.+?)[.!?]*',q,re.I)
    if indirect:
        q='Открой '+indirect[1]
    if re.match(r'^как (?:мне )?(?:открыть|запустить)\b',q,re.I):
        return Command(raw,task,'instruction',None,target=q.split()[-1].strip('?'))
    if re.match(r'^[«“"`].*(?:открой|запусти)',q,re.I):
        return Command(raw,task,'quote',None)
    veto=re.fullmatch(r'не (?:открывай|запускай) (.+?),? а (открой|запусти) (.+?)[!?.]*',q,re.I)
    denied=()
    amended=re.fullmatch(r'(открой|запусти) (.+?),\s*(?:ой,?\s*)?(?:лучше|точнее|вернее) (.+?),\s*(.+?) не (?:открывай|запускай)[.!?]*',q,re.I)
    if amended:
        denied=(_app(amended[4]),)
        if not denied[0] or _app(amended[2])!=denied[0] or _app(amended[3]) in (None,*denied):
            return Command(raw,task,'conflict',None,forbidden=denied)
        q=amended[1]+' '+amended[3]
    if veto:
        denied=(_app(veto[1]),)
        if not denied[0] or not _app(veto[3]) or _app(veto[3]) in denied:
            return Command(raw,task,'conflict',None,forbidden=denied)
        q=veto[2]+' '+veto[3]
    prepared=prepare(q if veto or amended or indirect or q!=raw.strip() else raw)
    if re.match(r'^(?:open|launch|можешь открыть|можешь запустить) ',q,re.I) and re.search(
            r'\b(?:если|if|unless|except|только при|при условии)\b',q,re.I):
        return Command(raw,task,'conflict',None)
    if indirect and (not prepared or re.search(r'\b(?:не|если|отмена|стоп|кроме)\b',q,re.I)):
        return Command(raw,task,'conflict',None)
    if indirect and re.fullmatch(r'[\w +#()-]+',indirect[1]):
        from .executive import resolve
        if resolve(indirect[1]) in (None,'?'):
            return Command(raw,task,'ambiguous',None,'открой',indirect[1],missing='application')
    # Quoted object names are data. Only the leading imperative authorizes dispatch.
    quoted=re.fullmatch(r'(открой|запусти) (?:приложение )?(?:«([^«»]+)»|"([^"]+)")[.!?]*',q,re.I)
    if quoted:
        name=quoted[2] or quoted[3]
        from .catalog import entries,verified
        found=[key for key,item in entries().items() if name in item.names and verified(item)]
        if len(found)==1 and not _app(name):
            return Command(raw,task,'catalog',raw,quoted[1].casefold(),name,correction='desktop:'+found[0])
        if _app(name):
            prepared=quoted[1]+' '+name
        elif not re.search(r'\.\w+$',name):
            return Command(raw,task,'ambiguous',None)

    if re.match(r'^(?:открой|запусти) ',q,re.I) and re.search(r'\b(?:без интернета|не запускай|не открывай)\b',q,re.I) and prepared==raw:
        prepared=None
    m=re.match(r'^(открой|запусти|назови|покажи|прочитай) (.+)',q,re.I|re.S)
    if not m:
        return Command(raw,task,'other',prepared)
    verb,target=m.groups()
    spec=parse(q)
    pick=position(q) if spec.desktop and 'файл' in q.casefold() else None
    condition=re.search(r'\bесли\b.*',q.casefold().rstrip(' !?.'))
    missing=''
    if condition and not CONDITION.search((prepared or '').casefold().rstrip(' !?.')):
        prepared=None
        missing='condition'
    return Command(raw,task,'request',prepared,verb.casefold(),target,
                   pick.stop if pick else None,'grid' if spec.visual else 'name' if 'по имени' in q.lower() else '',
                   spec.extension,condition[0] if condition else '',denied,
                   prepared if prepared and prepared!=raw else '',missing)
