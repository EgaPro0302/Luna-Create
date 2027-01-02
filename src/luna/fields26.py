"""Insert literal text into one named, empty native control. Never synthesize keystrokes."""
import re
from .atspi26 import safe_field
from .demonstrate26 import observe,version

FIELDS=re.compile(r'(?:покажи|перечисли|назови) (?:доступные )?поля (?:в окне|в приложении) (.{1,80})',re.I)
INSERT=re.compile(r'(?:введи|впиши|напечатай|вставь)(?: текст)? «([^«»\r\n]{1,256})» в поле «([^«»]+)»'
                  r' (?:в окне|в приложении) (.{1,80})',re.I)
SECRET=re.compile(r'(?:парол|секрет|токен|ключ|код входа|https?:|@|[0-9]{4}|[a-z0-9_-]{20}|'
                  r'password|token|key|secret|[\x00-\x1f\u202a-\u202e\u2066-\u2069])',re.I)


def handle(e,text,state,cancelled,progress):
    q=text.strip(' .!?')
    edit=INSERT.fullmatch(q)
    show=FIELDS.fullmatch(q)
    if not edit and not show:
        return
    e.outcome='forbidden'
    if not e.desktop or not e.approve or e.access.preset in ('deny','read'):
        return 'Нет разрешения на работу с окном.'
    if edit and (not safe_field(edit[2]) or SECRET.search(edit[1])):
        return 'Для этого поля или текста используй ручной ввод. Пароли и коды в чат не присылай.'
    name=edit[3] if edit else show[1]
    manager=e.desktop.windows
    target=manager.match(manager.list(),name)
    app=target['app']
    # No title-based application impersonation. No web, chat or shell editing.
    if (name.casefold() not in (app.casefold(),app.casefold().split('.')[-1],target['id'].casefold())
            or re.search('chrome|firefox|chromium|brave|telegram|discord|luna$|konsole|terminal|wallet|keepass',app,re.I)):
        return 'Для ввода укажи точное имя обычного приложения. Браузер и терминал заполняй вручную.'
    if any(e.access.decision(k,app,task=e.request_id) is False for k in ('screen','control')):
        return 'Доступ к приложению запрещён правилами.'
    revision=version(target)
    detail='Только названия доступных полей. Значения не копируются.'
    if edit:
        detail='Только пустое поле «'+edit[2]+'». Будет вставлено «'+edit[1]+'». Без Enter. Приложение может реагировать на изменение.'
    if not e.approve('Заполнение поля' if edit else 'Поля приложения',app+' · '+target['title'],detail):
        e.outcome='cancelled'
        return 'Отменено.'
    if cancelled() or revision!=version(target):
        raise InterruptedError
    if e.access.decision('screen',app,task=e.request_id,consume=True) is False:
        return 'Чтение окна запрещено.'
    if not edit:
        fields=observe(e,target,cancelled,fields=True)
        e.outcome='ok' if fields else 'unavailable'
        return ('\n'.join('· '+key for key in fields) or 'Подходящих полей нет.')
    with e.desktop.controller.action('Ввод · '+app,cancelled,app=app) as check:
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
