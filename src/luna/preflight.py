"""Conservative edits of launch requests before any router runs."""
import re

from .executive import ALIASES, normalize

_ACTION = r'(?:открой|запусти|open|launch|(?:можешь|можно) (?:мне )?(?:открыть|запустить))'
_PREFIX = re.compile(r'^(?:(?:луна?|luna|привет|пожалуйста)[!,]? )*'+_ACTION+r'(?:,? пожалуйста,?)? (?:мне )?(?:приложение )?',re.I)
_NEG = r"(?:не (?:открывай|запускай|открыть|запустить)|(?:do not|don['’]t) (?:open|launch))"
_EDIT = re.compile(r'(?<![,; ])[,; ]+(?:ой[, ]+)?(?:лучше|нет|точнее|вернее|вместо этого)[, ]+(?:только )?',re.I)
_ALIASES = {normalize(alias): key for key, names in ALIASES.items() for alias in names}
_ALIASES.update({'code':'code',normalize('фаре фокс'):'firefox'})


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
