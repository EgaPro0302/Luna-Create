"""User-sampled checkbox changes. Demonstrations exclude text fields. Explicit editing uses a separate request."""
import json
from pathlib import Path
import re
import select
import subprocess
from time import monotonic
from .atspi26 import safe

def version(target):
    # A launcher ID alone is insufficient after a binary replacement.
    stat=Path('/proc',str(target['pid']),'exe').stat()
    return [stat.st_dev,stat.st_ino,stat.st_mtime_ns]

def observe(e,target,cancelled,setting=None,*,fields=False,guard=None):
    def check():
        if guard:
            guard()
        if cancelled():
            raise InterruptedError
        windows=e.desktop.windows.list()
        if not any(all(w[k]==target[k] for k in ('id','app','pid','title')) for w in windows):
            raise ValueError('Окно изменилось. Покажи настройку заново.')
        if e.access.decision('screen',target['app'],task=e.request_id) is False:
            raise ValueError('Чтение окна запрещено.')
    check()
    request={'pid':target['pid'],'title':target['title']}
    if fields:
        request['fields']=True
    if setting:
        request['insert' if fields else 'set']=setting
    with subprocess.Popen(['/usr/bin/python3','-I',str(Path(__file__).with_name('atspi26.py'))],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0) as child:
        try:
            child.stdin.write(json.dumps(request).encode()+b'\n')
            end=monotonic()+3
            while monotonic()<end:
                if cancelled():
                    raise InterruptedError
                if not select.select([child.stdout],[],[],.05)[0]:
                    continue
                line=child.stdout.readline(65537)
                if line==b'ready\n' and setting:
                    check()
                    if cancelled():
                        raise InterruptedError
                    e.effect_requested=True
                    child.stdin.write(b'commit\n')
                    setting=None
                    continue
                if not line or len(line)>65536:
                    break
                check()
                return json.loads(line)
        finally:
            if child.poll() is None:
                child.kill()
    raise ValueError('Не удалось получить однозначный ответ AT-SPI. Проверь состояние вручную.')

def change(e,target,steps,cancelled,progress):
    app=target['app']
    done=0
    for name,value in steps:
        if not safe(name) or type(value)!=bool:
            raise ValueError('Недопустимый переключатель.')
        progress('',f'Проверка настройки · {name}')
        before=observe(e,target,cancelled)
        if name not in before:
            e.outcome='partial' if done else 'unavailable'
            return f'Подтверждено шагов · {done}. Настройка «{name}» недоступна.'
        if before[name]!=value:
            with e.desktop.controller.action(app+' · '+name+' → '+('вкл' if value else 'выкл'),cancelled,
                                             app=app,confirm=True) as check:
                check()
                observe(e,target,cancelled,(name,value))
                check()
            if observe(e,target,cancelled).get(name)!=value:
                e.outcome='partial' if done else 'unknown'
                return f'Подтверждено шагов · {done}. «{name}» не подтверждено. Повтора не было.'
        done+=1
    return f'Проверено настроек · {done}.'

def command(e,text,state,cancelled,progress):
    q=text.strip(' !?.').casefold().replace('ё','е')
    demo=state.get('demo')
    begin=re.fullmatch(r'покажу,? как я делаю(?: в (?:окне )?(.+))?',q)
    direct=re.fullmatch(r'(включи|выключи) настройку «([^»]+)» в (.+)',text.strip(' !?.'),re.I)
    replay=re.fullmatch(r'(повтори|покажи(?: мне)?|удали) прием ([\w -]{1,48})',q)
    finish=q in ('заверши демонстрацию','запиши шаг демонстрации')
    prefs=e.access.settings()
    if replay:
        item=prefs.value('demo26/'+replay[2],'')
        if not item:
            e.outcome='not_found'
            return 'Такого приёма нет.'
        if replay[1]=='удали':
            if not e.approve or not e.approve('Удаление приёма',replay[2],'Удалить сохранённые шаги?'):
                e.outcome='cancelled'
                return 'Приём сохранён без изменений.'
            if cancelled() or prefs.value('demo26/'+replay[2],'')!=item:
                raise InterruptedError
            prefs.remove('demo26/'+replay[2])
            return 'Приём удалён.'
        data=json.loads(item)
        if replay[1].startswith('покажи'):
            return data['app']+'\n'+summary(data['steps'])
    if begin and not begin[1]:
        e.outcome='waiting'
        return 'Укажи одно окно, например «Покажу, как я делаю в Kate». Поддерживаются только видимые флажки.'
    if q=='отмени демонстрацию':
        state.pop('demo',None)
        state.pop('review',None)
        e.outcome='cancelled'
        return 'Демонстрация отменена.'
    if demo and q in ('пауза демонстрации','продолжи демонстрацию'):
        demo['paused']=q.startswith('пауза')
        if demo['paused']:
            e.outcome='paused'
            return 'Демонстрация приостановлена.'
        demo['before']=observe(e,demo['target'],cancelled)
        return 'Изменения за время паузы исключены.'
    if match:=re.fullmatch(r'сохрани прием ([\w -]{1,48})',q):
        review=state.get('review')
        if not review or not state['memory']:
            e.outcome='waiting'
            return 'Сначала включи память и проверь шаги после демонстрации.'
        key='demo26/'+match[1]
        if prefs.contains(key):
            raise ValueError('Имя уже занято.')
        if cancelled():
            raise InterruptedError
        prefs.setValue(key,json.dumps(review,ensure_ascii=False))
        state.pop('review')
        return 'Сохранила проверенные шаги.'
    if not (begin or direct or replay or finish):
        return
    if not e.desktop or e.access.preset=='deny':
        e.outcome='forbidden'
        return 'Нет доступа к окнам.'
    if finish:
        if not demo or demo['paused']:
            e.outcome='waiting'
            return 'Нужна активная демонстрация.'
        after=observe(e,demo['target'],cancelled)
        steps=demo['steps']
        added=[(name,value) for name,value in after.items() if name in demo['before'] and demo['before'][name]!=value and safe(name)]
        if len(added)>1 or len(steps)+len(added)>12:
            raise ValueError('Меняй по одной настройке. Максимум 12 шагов.')
        steps.extend(added)
        demo['before']=after
        if q.startswith('заверши'):
            state.pop('demo')
            if not steps:
                e.outcome='unavailable'
                return 'Подтверждённых изменений нет.'
            state['review']=dict(app=demo['target']['app'],steps=steps,version=demo['version'])
            return summary(steps)+'\nПроверь шаги и скажи «Сохрани приём Название».'
        return summary(steps) or 'Изменений не вижу.'
    app=begin[1] if begin else direct[3] if direct else data['app']
    target=e.desktop.windows.match(e.desktop.windows.list(),app)
    if e.access.decision('screen',target['app'],task=e.request_id,consume=True) is False or not e.approve or not e.approve(
            'Чтение видимых флажков',target['app'],'Только выбранное окно. Без текста и нажатий клавиш.'):
        e.outcome='forbidden'
        return 'Доступ к окну не предоставлен.'
    if begin:
        before=observe(e,target,cancelled)
        if not before:
            raise ValueError('AT-SPI не нашёл доступных флажков в этом окне.')
        state.pop('review',None)
        state['demo']=dict(target=target,before=before,steps=[],paused=False,version=version(target))
        return 'Демонстрация · '+target['app']+'. Меняй один флажок и нажимай «Записать шаг».'
    steps=[(direct[2],direct[1].casefold()=='включи')] if direct else data['steps']
    if not direct and (target['app']!=app or version(target)!=data.get('version')):
        raise ValueError('Изменилось приложение.')
    return change(e,target,steps,cancelled,progress)

def summary(steps):
    return '\n'.join(f'{i}. {name} → '+('вкл' if value else 'выкл') for i,(name,value) in enumerate(steps,1))
