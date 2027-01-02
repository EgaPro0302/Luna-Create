"""Conservative command-word normalization. Never rewrite a file name or payload."""
import re

_LAYOUT = str.maketrans("qwertyuiop[]asdfghjkl;'zxcvbnm,.", 'йцукенгшщзхъфывапролджэячсмитьбю')
_VERBS = ('открой', 'запусти', 'найди', 'поищи', 'покажи', 'включи', 'вруби',
          'прочитай', 'потише', 'погромче', 'продолжи', 'пауза', 'стоп')
_ALIAS = {
    'otkroi':'открой', 'otkroy':'открой', 'otkroj':'открой', 'otkryi':'открой',
    'zapusti':'запусти', 'naidi':'найди', 'naydi':'найди', 'najdi':'найди',
    'pokazhi':'покажи', 'vklyuchi':'включи', 'vkluchi':'включи', 'vrubi':'вруби',
    'potishe':'потише', 'pogromche':'погромче', 'pauza':'пауза', 'stop':'стоп',
}
_NOUN = {'brauzer':'браузер', 'бразуер':'браузер', 'броузер':'браузер',
         'muzyku':'музыку', 'muziku':'музыку', 'музон':'музыку', 'музло':'музыку'}
_FILLERS = re.compile(r'^(?:(?:луна?|luna|ну|давай|блин|бля(?:ть|дь)?|пожалуйста|пж|плиз|плз)[!,]?\s+)+', re.I)
_ACTION = re.compile(
    r'\b(?:откр|закр|запуст|запуск|включ|выключ|удал|сотр|стер|перемест|переимен|созда|'
    r'добав|запис|запиш|сохран|наж|установ|скача|отправ|встав|напечат|печата|'
    r'прочита|прочти|найди|найти|ищи|иска|поищи|покаж|показа|перей|переключ|'
    r'вруб|отключ|приостанов|измен|исправ|поменя|замен|перенес|допис|сдела|'
    r'чисти|очист|разреш|запомн|сним|сфотограф|скриншот|посмотр|смотр|'
    r'open|launch|rename|delete|move|create|run|send|install|save|write)\w*')
_QUOTED = re.compile(r'«[^»]*»|"[^"]*"|“[^”]*”|‘[^’]*’|\x60[^\x60]*\x60')


def _single_slip(word, candidate):
    """One omission, doubled letter or adjacent transposition of a long verb."""
    if abs(len(word)-len(candidate)) > 1 or len(word)<5:
        return False
    if len(word)==len(candidate):
        return any(word[:i]+word[i:i+2][::-1]+word[i+2:]==candidate
                   for i in range(len(word)-1))
    short,long = sorted((word,candidate),key=len)
    return any(long[:i]+long[i+1:]==short for i in range(1,len(long)))


# Only syntax can be repaired here. A fuzzy application name never grants a
# launch, and the argument of a file, search or text command is never edited.
_CONNECTIVE = re.compile(r'^(?:(?:а |и )?(?:теперь|дальше|затем|потом|сейчас)[, ]+|а еще |а ещё )', re.I)
_POLITE = {'пожалуйста', 'плиз', 'пж', 'плз', 'пжлст', 'пжлс', 'пожалуйcта', 'пжалста'}
_LEAD = re.compile(r'([а-яёa-z]+)(?:[,!]?\s+)', re.I)
_ACTIONS = ('переключись','поставь','переименуй','вернись','перейди','расскажи',
            'перенеси','сделай','воспроизведи','выполни','объясни','сохрани','проверь',
            'назови','скопируй','отмени','закрой','повтори','откройте','запустите')


def _close_word(word, reference):
    # A single insertion, deletion, substitution or transposition.
    if word == reference:
        return True
    if len(word)<5 or len(word)>len(reference)+1:
        return False
    if len(word)==len(reference) and sum(x!=y for x,y in zip(word,reference))==1:
        return True
    return _single_slip(word,reference)


def _please(word):
    word=word.casefold()
    return word in _POLITE or _close_word(word,'пожалуйста')


def _lead(text):
    q = text.lstrip()
    for _ in range(6):
        prior=q
        q=_FILLERS.sub('',q)
        q=_CONNECTIVE.sub('',q)
        head=_LEAD.match(q)
        if head and _please(head[1]):
            q=q[head.end():]
        if q==prior:
            break
    return q


def _launch_request(q):
    """Recognize requests, not questions about the ability or about a command."""
    form = re.fullmatch(
        r'(?:(?:ты )?можешь(?: ли ты)?|можно|не мог(?:ла)? бы ты|не могла бы|не мог бы|'
        r'будь добр[а]?|будь любез(?:ен|на))[, ]+(?:мне )?(?:пожалуйста[, ]+)?'
        r'(открыть|запустить|открой|запусти) (.+)',q,re.I)
    if form:
        return ('открой' if form[1].casefold().startswith('откр') else 'запусти')+' '+form[2]
    return q


def _clean_object(tail):
    # Only for a standalone application or playback target. Never alter quoted
    # operands, URLs, paths, clauses and filenames with extensions.
    if tail.strip().casefold().translate(_LAYOUT) in ('браузер','музыку','калькулятор'):
        return ' '+tail.strip().casefold().translate(_LAYOUT)
    match=re.fullmatch(r'[, ]*([а-яёa-z0-9 ,+_-]+?)([.!?]*)',tail,re.I)
    if not match:
        return tail
    words=match[1].split()
    if not words or len(words)>9:
        return tail
    first,last=0,len(words)
    while first<last and (_please(words[first].strip(',')) or words[first].casefold().strip(',')=='мне'):
        first+=1
    while last>first and _please(words[last-1].strip(',')):
        last-=1
    obj=' '.join(words[first:last]).strip(', ')
    if not obj or re.search(r'\b(?:нет|не|без|если|вместо|кроме|только|или|но|папк\w*|файл\w*|документ\w*|проект\w*|поиск\w*|текст\w*|ссылк\w*|сайт\w*)\b',obj,re.I):
        return tail
    key=obj.casefold()
    noun=_NOUN.get(key, key.translate(_LAYOUT))
    for target in ('браузер','музыку','калькулятор'):
        if noun==target or _close_word(key,target) and key.startswith(target[:2]):
            return ' '+target+match[2]
    if first or last<len(words):
        from .applications import CATALOG, browser_key
        from .executive import ALIASES
        if browser_key(key) or any(key in aliases for d in (CATALOG,ALIASES) for aliases in d.values()):
            return ' '+obj+match[2]
    return tail


def normalize(text: str) -> str:
    q=_launch_request(_lead(text))
    verb=re.match(r'([а-яёa-z]{2,20})(?=[,\s]|[!?.]*$)',q,re.I)
    if not verb:
        return text
    raw=verb[1].casefold()
    # A missing ы would reverse the meaning of выключи and выруби.
    # Preserve the entire negative/off verb before typo repair.
    if raw.startswith(('выключ','выруб','отключ')):
        return q
    mapped=_ALIAS.get(raw,raw)
    if raw.translate(_LAYOUT) in _VERBS:
        mapped=raw.translate(_LAYOUT)
    if mapped not in _VERBS and mapped not in _ACTIONS:
        choices=[v for v in _VERBS if _single_slip(raw,v)]
        if len(choices)!=1:
            return text
        mapped=choices[0]
    mapped={'откройте':'открой','запустите':'запусти'}.get(mapped,mapped)
    tail=q[verb.end():]
    if mapped in ('открой','запусти','включи','вруби'):
        tail=_clean_object(tail)
        if mapped in ('включи','вруби') and re.fullmatch(r' [\w +()-]+[.!?]*',tail):
            from .preflight import _app
            from .applications import role
            obj=tail.casefold().strip(' !?.')
            if _app(obj) or role(obj):
                mapped='запусти'
    return (verb[1] if mapped==raw else mapped)+tail


def explain_only(text: str) -> bool:
    """Identify a veto or discussion of an action before entering any adapter."""
    q = ' '.join(_lead(text).casefold().replace('ё','е').split())
    if q.startswith(('как назыв','а как назыв')) or q in ('как это сделать','как показать рабочий стол') or not _ACTION.search(q):
        return False
    if re.fullmatch(r'покажи(?: мне)?,? как это сделать[.!?]*',q):
        return False
    if q.startswith(('покажу, как я делаю','покажу как я делаю')):
        return False
    if re.match(r'^[«"“‘\x27\x60]',q):
        return True
    prose = _QUOTED.sub(' ',q)
    # preflight.command validates both targets and rejects aliases of one app.
    if re.fullmatch(r'не (?:открывай|запускай) [\w +()-]+,? а (?:открой|запусти) [\w +()-]+[.!?]*',q):
        return False
    if re.match(r"^(?:(?:а |ты |только |просто |пока |ни в коем случае )*не |"
                r"никогда не |не надо |без выполнения|do not |don['’]t |how (?:to|do i|can i) )",q):
        return True
    if re.search(r'\b(?:если (?:я |тебе )?(?:скажу|напишу|прошу|попрошу|сказать|написать|'
                 r'попросить|ввести|дать команду)|что (?:ты )?(?:сделаешь|будет|произойдет),? если|'
                 r'только объясни|просто объясни|только расскажи|без (?:запуска|выполнения|действий))\b',prose):
        return True
    if re.match(r'^(?:а )?(?:подскажи|покажи мне как|объясни|обьясни|поясни|расскажи|'
                r'помоги понять|скажи|напомни|интересно|можешь объяснить|дай инструкцию|'
                r'что значит|что означает|что делает команда|как)\b',q):
        if re.search(r'\b(?:как|команда|команду|фраза|фразу|значит|означает|инструкцию)\b',q):
            return True
        if q.startswith('подскажи'):
            return True
    return False


def guidance(text: str) -> str:
    q = text.casefold().replace('ё','е')
    if not re.search(r'\b(?:как|объясни|поясни|почему|подскажи|расскажи|инструкци\w*|how)\b',q):
        return 'Действий не выполняю. Для запуска нужна прямая команда.'
    if re.search(r'переимен|созда\w* папк|удал',q):
        return ('В Dolphin выбери нужную папку. Для создания папки нажми Ctrl+Shift+N. '
                'Для переименования выдели объект и нажми F2. Для переноса в корзину проверь выбор и нажми Delete.')
    if re.search('вкладк|ссылк',q):
        return 'В браузере нажми Ctrl+T для новой вкладки. Введи адрес и нажми Enter. Для перехода между вкладками нажимай Ctrl+Tab.'
    if re.search('файл|папк|документ',q):
        return 'Открой Dolphin сочетанием Meta+E. Найди нужную папку и открой документ двойным щелчком.'
    if re.search('скриншот|снимок экрана',q):
        return 'Нажми Print Screen, выбери область в Spectacle и проверь снимок перед сохранением.'
    if re.search(r'откр|запуск|запуст|open|launch',q):
        return 'Нажми Meta, введи название приложения в меню KDE и нажми Enter. Для браузера по умолчанию можно ввести «браузер».'
    return 'Действий не выполняю. Уточни, в каком приложении нужен пошаговый совет.'
