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
_FILLERS = re.compile(r'^(?:(?:луна|luna|ну|давай|блин|бля(?:ть|дь)?|пожалуйста|пж|плиз|плз)[!,]?\s+)+', re.I)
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


def normalize(text: str) -> str:
    q = _FILLERS.sub('',text.lstrip())
    verb = re.match(r'([а-яёa-z]{2,20})(?=\s|[!?.]*$)',q,re.I)
    if not verb:
        return text
    raw = verb[1].casefold()
    mapped = _ALIAS.get(raw,raw)
    if raw.translate(_LAYOUT) in _VERBS:
        mapped = raw.translate(_LAYOUT)
    if mapped not in _VERBS:
        choices = [v for v in _VERBS if _single_slip(raw,v)]
        if len(choices)!=1:
            return text
        mapped = choices[0]
    tail = q[verb.end():]
    if mapped in ('открой','запусти','включи','вруби'):
        # Match only a complete generic object. A URL, path, search or text
        # argument may contain the same token and must stay byte-for-byte intact.
        obj = re.fullmatch(r'\s+([,а-яёa-z]+)([.!?]*)',tail,re.I)
        if obj:
            noun = obj[1].casefold()
            fixed = _NOUN.get(noun,noun.translate(_LAYOUT))
            if fixed in ('браузер','музыку','калькулятор') and fixed!=noun:
                tail = ' '+fixed+obj[2]
    return (verb[1] if mapped==raw else mapped)+tail


def explain_only(text: str) -> bool:
    """Identify a veto or discussion of an action before entering any adapter."""
    q = ' '.join(_FILLERS.sub('',text.lstrip()).casefold().replace('ё','е').split())
    if q.startswith(('как назыв','а как назыв')) or q in ('как это сделать','как показать рабочий стол') or not _ACTION.search(q):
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
