"""Read-only, offline answers. Never request permissions or start a model here."""
import re
from .config import VERSION,build_id,public_name,model_identity,profiles


def identify(text):
    q=' '.join(text.casefold().replace('ё','е').split()).strip(' !?.')
    q=re.sub(r'^(?:луна?|luna),? ','',q)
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
                'Для поиска в интернете нужен доступ к сети. Проверить состояние можно командой «Диагностика».')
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
