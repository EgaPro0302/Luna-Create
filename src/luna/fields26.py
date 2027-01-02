"""Insert literal text into one named, empty native control. Never synthesize keystrokes."""
import json
import re
from .atspi26 import NAVIGATION,safe_field
from .demonstrate26 import observe,version,focus,summary

FIELDS=re.compile(r'(?:покажи|перечисли|назови|какие(?: есть)?) (?:доступные )?поля (?:в окне|в приложении) (.{1,80})',re.I)
BUTTONS=re.compile(r'(?:покажи|перечисли|назови|какие(?: есть)?) (?:доступные )?кнопки (?:в окне|в приложении) (.{1,80})',re.I)
PRESS=re.compile(r'(?:нажми|кликни)(?: на)? кнопку «([^«»]+)» (?:в окне|в приложении) (.{1,80})',re.I)
INSERT=re.compile(r'(?:введи|впиши|напечатай|вставь)(?: текст)? «([^«»\r\n]{1,256})» в поле «([^«»]+)»'
                  r' (?:в окне|в приложении) (.{1,80})',re.I)
SECRET=re.compile(r'(?:парол|секрет|токен|ключ|код входа|https?:|@|[0-9]{4}|[a-z0-9_-]{20}|'
                  r'password|token|key|secret|[\x00-\x1f\u202a-\u202e\u2066-\u2069])',re.I)


def handle(e,text,state,cancelled,progress):
    q=text.strip(' .!?')
    if re.fullmatch(r'покажи(?: мне)?,? как это сделать',q,re.I):
        demo=state.get('review')
        if not demo and state.get('last_demo') and state.get('memory'):
            demo=json.loads(e.access.settings().value('demo26/'+state['last_demo'],'null'))
        if not demo:
            e.outcome='waiting'
            return 'Какой приём объяснить? Укажи название, например «Покажи приём Оформление».'
        return 'Открой окно '+demo['app']+'.\n'+summary(demo['steps'])
    edit=INSERT.fullmatch(q)
    show=FIELDS.fullmatch(q)
    buttons=BUTTONS.fullmatch(q)
    press=PRESS.fullmatch(q)
    previous=state.pop('button_list',None)
    shorthand=re.fullmatch(r'открой (настройки|параметры|справку) в (?:(?:окне|приложении) )?([\w -]{1,80})',q,re.I)
    if shorthand:
        e.outcome='waiting'
        hint='Сначала попроси показать кнопки в окне с точным названием приложения.'
        if not previous or not e.access or previous[3]!=e.access.generation:
            return hint
        name=previous[0]
        forms={name.casefold()}
        if name.endswith(('а','я')):
            forms.add(name[:-1].casefold()+'е')
        label=shorthand[1].casefold().replace('справку','справка')
        labels=[x for x in previous[4] if x.casefold()==label]
        if shorthand[2].casefold() not in forms or len(labels)!=1:
            return hint
        press=PRESS.fullmatch('Нажми кнопку «'+labels[0]+'» в окне '+name)
        if not press:
            return hint
    if not (edit or show or buttons or press):
        return
    e.outcome='forbidden'
    if not e.desktop or not e.approve or e.access.preset in ('deny','read'):
        return 'Нет разрешения на работу с окном.'
    if edit and (not safe_field(edit[2]) or SECRET.search(edit[1])):
        return 'Для этого поля или текста используй ручной ввод. Пароли и коды в чат не присылай.'
    if press and press[1].casefold() not in NAVIGATION:
        return 'Через AT-SPI можно открыть только настройки или справку. Другие кнопки нажимай вручную.'
    name=edit[3] if edit else press[2] if press else (show or buttons)[1]
    manager=e.desktop.windows
    target=manager.match(manager.list(),name)
    app=target['app']
    if shorthand and (target['id'],target['pid'])!=previous[1:3]:
        e.outcome='waiting'
        return 'Окно изменилось. Запроси список кнопок заново.'
    # No title-based application impersonation. No web, chat or shell editing.
    if (name.casefold() not in (app.casefold(),app.casefold().split('.')[-1],target['id'].casefold())
            or re.search('chrome|firefox|chromium|brave|telegram|discord|luna$|konsole|terminal|wallet|keepass',app,re.I)):
        return 'Для ввода укажи точное имя обычного приложения. Браузер и терминал заполняй вручную.'
    if any(e.access.decision(k,app,task=e.request_id) is False for k in ('screen','control')):
        return 'Доступ к приложению запрещён правилами.'
    revision=version(target)
    detail='Только названия доступных полей. Значения не копируются.'
    title='Поля приложения'
    if buttons:
        title='Кнопки приложения'
        detail='Только названия доступных безопасных кнопок, без нажатий.'
    if press:
        title='Открыть раздел'
        detail='Активировать окно и один раз нажать кнопку «'+press[1]+'».'
    if edit:
        title='Заполнение поля'
        detail='Активировать окно. Только пустое поле «'+edit[2]+'». Будет вставлено «'+edit[1]+'». Без Enter. Приложение может реагировать на изменение.'
    if not e.approve(title,app+' · '+target['title'],detail):
        e.outcome='cancelled'
        return 'Отменено.'
    if cancelled() or revision!=version(target):
        raise InterruptedError
    if e.access.decision('screen',app,task=e.request_id,consume=True) is False:
        return 'Чтение окна запрещено.'
    if show or buttons:
        controls=observe(e,target,cancelled,fields=bool(show),buttons=bool(buttons))
        if buttons and controls:
            state['button_list']=(name,target['id'],target['pid'],e.access.generation,tuple(controls))
        e.outcome='ok' if controls else 'unavailable'
        return ('\n'.join('· '+key for key in controls) or 'Подходящих элементов нет.')
    with e.desktop.controller.action(title+' · '+app,cancelled,app=app) as check:
        check()
        focus(e,target,check)
        if press:
            known={w['id'] for w in manager.list()}
            label=press[1]
            if label not in observe(e,target,cancelled,buttons=True,guard=check):
                e.outcome='waiting'
                return 'Нужна одна видимая кнопка с этим названием.'
            e.outcome='unknown'
            observe(e,target,cancelled,label,buttons=True,guard=check)
            for _ in range(15):
                check()
                current=manager.active(manager.list())
                if (current and current['id'] not in known and current['pid']==target['pid']
                        and label.casefold() in current['title'].casefold()):
                    e.outcome='ok'
                    return 'Открыто окно «'+label+'».'
                e.desktop.controller.stop.wait(.08)
            return 'Не удалось подтвердить новое окно. Повторного нажатия не было.'
        progress('','Сверяю окно и пустое поле')
        check()
        fields=observe(e,target,cancelled,fields=True,guard=check)
        if not fields.get(edit[2]):
            e.outcome='waiting'
            return 'Нужно одно видимое пустое поле с этим названием. Ничего не меняла.'
        if revision!=version(target):
            raise InterruptedError
        e.outcome='unknown'
        try:
            result=observe(e,target,cancelled,(edit[2],edit[1]),fields=True,guard=check)
        except (ValueError,OSError):
            return 'Результат не подтверждён. Проверь поле вручную. Повтора не было.'
        if result.get('verified') is True:
            e.outcome='ok'
            return 'Текст проверен в поле «'+edit[2]+'». Enter не нажимала.'
        return 'Не удалось сверить текст. Повтора не было.'
