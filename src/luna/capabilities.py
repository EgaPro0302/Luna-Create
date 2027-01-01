"""Read-only, offline answers. Never request permissions or start a model here."""
import re
from .config import VERSION,build_id,public_name,model_identity,profiles


def identify(text):
    q=' '.join(text.casefold().replace('ё','е').split()).strip(' !?.')
    q=re.sub(r'^(?:луна?|luna),? ','',q)
    q=re.sub(r',? (?:луна|luna)$','',q)
    if re.fullmatch(r'(?:расскажи,? )?(?:что (?:ты )?(?:умеешь|можешь)(?: делать)?|какие у тебя (?:функции|возможности)|помощь|справка)',q):
        return 'help'
    if re.fullmatch(r'(?:почему (?:ты )?не видишь (?:мой )?экран|видишь (?:ли ты )?(?:мой )?экран)',q):
        return 'capture_status'
    if re.fullmatch(r'(?:проверь,? все ли работает|диагностика|версия сборки)',q):
        return 'diagnostic'
    if re.fullmatch(r'(?:а )?(?:точное|полное|техническое) название(?: модели| весов)?',q):
        return 'weights'


def describe(engine,kind):
    if kind=='help':
        return ('Я Luna. Могу объяснить тему, посчитать, разобрать прикреплённый документ или фото. '
                'С твоего разрешения могу искать файлы, запускать программы и читать видимую часть экрана. '
                'Для поиска в интернете нужен доступ к сети. Проверить состояние можно командой «Диагностика».'+'\n\n'+'\n\n'.join(k+'\n'+v for k,v in sections(engine).items()))
    screen=engine.screen
    access=engine.access
    if kind in ('capture_status','diagnostic'):
        if not screen:
            capture='Захват экрана не подключён.'
        elif access and access.preset=='deny':
            capture='Захват запрещён настройками доступа.'
        else:
            capture='Захват · '+screen.status_text
            if screen.state!='Активно':
                capture+='\nВ меню «Экран» выбери источник и подтверди доступ в KDE.'
        if kind=='capture_status':
            return capture
    running=engine.process and engine.process.poll() is None and engine.identity
    selected=public_name(engine.model)
    if running:
        model=engine.identity[0]
        spec=model_identity(model)
        label=public_name(model)
        if kind=='weights':
            label+=' · '+spec['base']+' · '+spec['quantization']
        details=label if engine.model==model else f'Загружена {label}. Выбрана {selected}.'
    else:
        details=f'Выбрана {selected}. Сейчас модель не загружена.'
    if kind!='diagnostic':
        return details
    from .web import mode
    from .thinking import LABELS,normalize
    installed=', '.join(p.title for p in profiles().values() if p.installed)
    return '\n'.join((f'Luna {VERSION} · {build_id() or "локальные исходники"}',
        details,'Режим мышления · '+LABELS[normalize(engine.thinking)],'Файлы моделей по размеру · '+(installed or 'не найдены'),
        capture,'Режим доступа · '+(access.preset if access else 'нет'),
        'Интернет · '+mode(access)+' (соединение не проверялось)',
        'Состояние на момент запроса. Пробные действия не выполнялись.'))


def sections(engine):
    from .web import mode
    access=engine.access
    allowed=access and access.preset not in ('deny','read')
    files=access and access.allows(engine.tool_root,'list_directory')
    now=['Точная математика, справка, работа с вложениями']
    needed=[]
    for ok,label in ((files,'Список файлов выбранной папки'),(mode(access)=='auto','Автоматический поиск в интернете'),
                     (allowed and access.settings().value('control',False,type=bool),'Управление приложениями')):
        (now if ok else needed).append(label)
    return {'Доступно сейчас':'\n'.join(now),
            'Нужен доступ или настройка':'\n'.join(needed+['Чтение вкладки требует разрешения Firefox.']),
            'Экспериментально':'Определение расположения значков. Автооткрытие по сетке выключено.',
            'Запланировано':'Проверка чтения вкладок Chromium в отдельном профиле.'}


def preference(engine,text):
    from .applications import browser_key
    q=re.sub(r'^(?:луна|luna),? ','',text.strip(' !?.'),flags=re.I).casefold().replace('ё','е')
    if re.fullmatch(r'(?:какой (?:у тебя |сейчас )?режим мышления(?: включен)?|режим мышления|какой режим мышления сейчас)',q):
        from .thinking import LABELS,normalize
        return ('Выбран режим «'+LABELS[normalize(engine.thinking)]+'». Изменить его можно рядом с выбором модели. '
                'В Luna Max доступно встроенное рассуждение, в Lite и Medium — подсказки и проверка формата. '
                'Обычные команды выполняются сразу.')
    if not engine.access:
        return
    settings=engine.access.settings()
    if q in ('покажи предпочтения','мои настройки луны'):
        from .choices26 import read,describe as choice
        result=['Браузер · '+settings.value('prefs/browser','системный'),
                'Порядок файлов · '+settings.value('prefs/order','уточнять')]
        for key,row in read(engine.access).items():
            result.append(('Подтверждено' if row['confirmed'] else 'Предложение')+' · '+
                          choice(key,row['value'])+' · '+row['source']+' · '+row['date'][:10])
        return '\n'.join(result)
    if q in ('забудь браузер','удали предпочтение браузера','забудь порядок файлов','удали предпочтения'):
        if q=='удали предпочтения':
            from .choices26 import forget_music
            forget_music(engine)
            settings.remove('choices26')
        settings.remove('prefs' if q=='удали предпочтения' else 'prefs/browser' if 'браузер' in q else 'prefs/order')
        return 'Настройки обновлены.'
    m=re.fullmatch(r'(?:запомни[:,]? (?:мой )?браузер(?: по умолчанию)?[ —:]+|всегда открывай сайты в )(.+)',q)
    if m:
        browser=browser_key(m[1])
        if not browser:
            engine.outcome='waiting'
            return 'Укажи Firefox, Chrome, Chromium или Brave.'
        settings.setValue('prefs/browser',browser)
        return 'Браузер для сайтов · '+browser
    if m:=re.fullmatch(r'(?:запомни[:,]? порядок файлов[ —:]+|всегда считай файлы )(по имени|по расположению(?: значков)?)',q):
        settings.setValue('prefs/order',m[1])
        return 'Порядок файлов · '+m[1]


def local_clock(text,now=None):
    """Use the local civil clock only for unambiguous questions about this device."""
    if len(text)>150:
        return
    q=' '.join(text.casefold().replace('ё','е').split()).strip(' !?.')
    q=re.sub(r'^(?:луна|luna),? |^(?:скажи|подскажи),? ','',q)
    short=re.search(r'[.?!, ]+(?:ответь )?(одним словом|только дату|только время|только число)$',q)
    if short:
        q=q[:short.start()]
    time=bool(re.fullmatch(r'(?:который (?:сейчас )?час|сколько (?:сейчас )?времени|'
                           r'какое сейчас время|текущее время|который час сейчас)',q))
    day=re.fullmatch(r'(?:какой (сегодня|вчера|завтра|послезавтра|позавчера) (?:(?:был|будет) )?день(?: недели)?|'
                     r'какой день(?: недели)? (?:был |будет )?(сегодня|вчера|завтра|послезавтра|позавчера))',q)
    date=re.fullmatch(r'(?:какое (?:сегодня |сейчас )число|какая (?:сегодня |сейчас )дата|'
                      r'какая дата сегодня|какое число сегодня|сегодняшняя дата)',q)
    if not (time or day or date):
        return
    from datetime import datetime,timedelta
    current=now or datetime.now().astimezone()
    if time:
        return current.strftime('%H:%M') if not short or short[1]=='только время' else None
    if day:
        if short and short[1]!='одним словом':
            return
        offset={'позавчера':-2,'вчера':-1,'сегодня':0,'завтра':1,'послезавтра':2}[day[1] or day[2]]
        weekday=(current.date()+timedelta(days=offset)).weekday()
        return ('Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье')[weekday]
    if short and short[1]=='только число':
        return str(current.day)
    return current.strftime('%d.%m.%Y') if not short or short[1]=='только дату' else None
