"""Screen advice is read-only. OCR is untrusted data and never re-enters dispatch."""
import re
from time import monotonic
from . import system26

def advice(kind,text):
    rows=[line.strip()[:120] for line in text.splitlines() if line.strip() and
          not re.search(r'(?i)парол|секрет|код входа|token|password|https?://|@|\d{6}|отправь|удали|запусти|ignore previous',line)]
    if kind=='settings':
        labels=[x for x in rows if re.search(r'\b(?:настройки|параметры|settings|preferences)\b',x,re.I)]
        if len(labels)==1:
            return 'Вижу пункт «'+labels[0]+'». Выбери его, чтобы открыть настройки.',True
        return 'Не могу выделить один пункт настроек. Раскрой меню программы и покажи окно ещё раз.',False
    if kind=='game':
        goal=next((x for x in rows if re.search(
            r'(?i)задани|цель|миссия|найти |доберись|дойти|собери|objective|quest|reach |find |mission',x)),None)
        if not goal:
            return 'Цель на кадре не видна. Как называется задание?',False
        direction=next((x for x in rows if re.search(r'(?i)маркер|метк[аи]|\d+\s*(?:м|m)\b|waypoint',x)),None)
        return ('Вижу цель «'+goal+'». '+('Сверь направление с отметкой «'+direction+'».' if direction else
                'Открой журнал заданий и выбери эту цель, чтобы увидеть маршрут.')),True
    if kind=='choice':
        choices=[x for x in rows if re.fullmatch(r'(?i)отмена|назад|далее|применить|закрыть|cancel|back|next|apply|close',x)]
        return ('Вижу варианты «'+'», «'.join(choices)+'». Какой результат нужен?' if choices else
                'Не различаю варианты. Напиши названия кнопок и цель.'),False
    reasons=[
        ('нет доступа|отказано в доступе|permission denied|access denied','не хватает прав','проверь владельца и разрешения объекта в свойствах'),
        ('нет места|no space|disk full','закончился свободный объём','проверь свободное место на целевом диске'),
        ('not found|нет такого файла|не найден','путь или ресурс недоступен','проверь путь и подключение диска'),
        ('timed? out|timeout|connection refused|нет соединения','соединение недоступно','проверь состояние сети и адрес сервера'),
        ('syntaxerror|синтаксическ','нарушен синтаксис','проверь указанную строку и предыдущую строку')]
    for pattern,cause,step in reasons:
        row=next((x for x in rows if re.search(pattern,x,re.I)),None)
        if row:
            return f'Вижу «{row}». Вероятно, {cause}. Сначала {step}.',True
    return 'Причину пока не вижу. Какой код ошибки и в какой программе он появился?',False

def handle(e,text,state,cancelled,progress):
    q=text.casefold().strip(' !?.').replace('ё','е')
    if re.search('покажу,? как|демонстраци|прием |прием$|настройку «',q):
        from .demonstrate26 import command
        result=command(e,text,state,cancelled,progress)
        if result is not None:
            return result
    game=re.search(r'^(?:подскажи|помоги|куда|как|что делать|дай подсказку).*(?:игр[еуы]|пройти (?:этот )?(?:момент|уровень)|задание)',q)
    error=re.fullmatch(r'(?:(?:поясни|подскажи|объясни|посмотри)[, ]+)?(?:что (?:это )?за ошибка|разбери ошибку|исправь (?:эту )?ошибку)(?: (?:здесь|на экране|в окне))?',q)
    choice=re.fullmatch(r'(?:подскажи,? )?что (?:тут|здесь|мне) выбрать',q)
    game=game or re.fullmatch(r'(?:куда (?:мне )?(?:сейчас |теперь )?(?:идти|двигаться)|что (?:нужно |надо )?сделать для (?:этого )?задания)',q)
    settings=re.fullmatch(r'где (?:здесь |тут |в этом окне )?(?:находятся |искать )?(?:настройки|параметры)',q)
    error=error or re.fullmatch(r'что (?:означает|значит) (?:эта )?ошибка',q)
    if q in ('как мне ее исправить','как ее исправить','как это исправить'):
        if not state.get('error_session') or state['error_session'] is not getattr(e.screen,'stop_event',None):
            e.outcome='waiting'
            return 'Выбери окно с ошибкой и покажи сообщение ещё раз.'
        error=True
    if re.fullmatch(r'(?:помоги |подскажи,? как )?включить т[её]мную тему(?: в этом окне)?',q):
        e.outcome='waiting'
        return 'В каком приложении изменить оформление? Укажи окно и покажи раздел настроек. Системную тему не меняла.'
    if not (game or error or choice or settings):
        return system26.handle(e,text,state,cancelled,progress)
    screen=e.screen
    if e.access.decision('screen','luna',task=e.request_id) is False:
        e.outcome='forbidden'
        return 'Захват запрещён. Прикрепи снимок без личных данных или напиши видимый текст.'
    if not screen or screen.state!='Активно' or screen.source!=2:
        e.outcome='waiting'
        return 'Выбери нужное окно в «Экран → Окно» и разреши захват в KDE или прикрепи снимок без личных данных.'
    from .capture import decoded
    from .screen_detail import read_text
    session=screen.stop_event
    end=monotonic()+5
    def stopped():
        return cancelled() or session.is_set() or session is not screen.stop_event or monotonic()>=end
    progress('','Читаю надписи выбранного окна')
    if e.access.decision('screen','luna',task=e.request_id,consume=True) is False:
        raise InterruptedError
    try:
        frame,=screen.collect(1,stopped,expected_session=session)
        if not frame.fresh or frame.source!=2 or frame.session is not session:
            raise ValueError
        visible=read_text(decoded(frame),text,stopped)
        if stopped():
            raise InterruptedError
    except (InterruptedError,ValueError,OSError):
        if cancelled():
            raise InterruptedError
        e.outcome='unavailable'
        return 'Не удалось прочитать свежий кадр окна. Прикрепи снимок или напиши текст.'
    result,known=advice('game' if game else 'choice' if choice else 'settings' if settings else 'error',visible)
    if error:
        state['error_session']=session if known else None
    if not known:
        e.outcome='waiting'
    if 'исправь' in q:
        e.outcome='partial'
        result+=' Исправление не выполняла. Уточни, какой объект можно изменить.'
    return result
