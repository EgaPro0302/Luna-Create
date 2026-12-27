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
    installed=', '.join(p.title for p in profiles().values() if p.installed)
    return '\n'.join((f'Luna {VERSION} · {build_id() or "локальные исходники"}',
        details,'Файлы моделей по размеру · '+(installed or 'не найдены'),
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
    if not engine.access:
        return
    settings=engine.access.settings()
    if q in ('покажи предпочтения','мои настройки луны'):
        return ('Браузер · '+settings.value('prefs/browser','системный')+
                '\nПорядок файлов · '+settings.value('prefs/order','уточнять'))
    if q in ('забудь браузер','удали предпочтение браузера','забудь порядок файлов','удали предпочтения'):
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
