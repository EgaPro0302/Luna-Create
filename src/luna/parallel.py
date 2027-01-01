"""One local read, one public search and one serialized foreground action."""
import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from threading import Event,Lock
from types import SimpleNamespace
from .pilot import Run
from .task_state import Checkpoint,UNKNOWN,SUCCESS,FAILURE
from .file_tools import inspect,validate_root
from .review import MissingSource

PUBLIC=('Go','Python','Rust','Java','JavaScript','TypeScript','Qt','Kotlin','SQLite','PostgreSQL','Git','Docker')
PROJECT=re.compile(r'(открой|проверь|изучи) проект ([\w-]{1,64})(?: в (vs code|vscode|ви эс код))?',re.I)
SEARCH=re.compile(r'(?:найди|поищи) документацию (?:по )?(.+?)(?: и (?:объясни|разбери) ошибку(?: в ([\w-]+\.py))?)?',re.I)


class Tasks:
    def __init__(self,names):
        self.lock=Lock()
        self.stops={name:Event() for name in names}
        self.states={name:'В очереди' for name in names}

    def snapshot(self):
        with self.lock:
            return [(name,state,name in self.stops) for name,state in self.states.items()]

    def cancel(self,name):
        with self.lock:
            if name not in self.stops:
                return False
            self.stops[name].set()
            self.states[name]='Остановка'
            return True

    def execute(self,name,fn,cancelled):
        with self.lock:
            flag=self.stops[name]
            self.states[name]='В работе'
        def stop():
            return flag.is_set() or cancelled()
        state='Ошибка'
        try:
            if stop():
                raise InterruptedError
            state,text=fn(stop)
            return state,text
        except InterruptedError:
            state='Отменено'
            return state,'Операция отменена.'
        except (ValueError,OSError) as exc:
            return state,str(exc) if isinstance(exc,ValueError) else 'Источник недоступен.'
        finally:
            with self.lock:
                self.stops.pop(name,None)
                self.states[name]=state


def analyze(engine,name,filename,progress,stop):
    run=Run(engine,progress,stop)
    identity=run.call('project',name)
    tried=[]
    for module in ([filename] if filename else ['main.py','app.py','engine.py','router.py']):
        try:
            path,code,revision=run.call('read',name,module)
        except MissingSource:
            continue
        try:
            ast.parse(code)
            error=''
        except SyntaxError as exc:
            error=f'{path}:{exc.lineno} — синтаксическая ошибка Python · {exc.msg}.'
        if identity!=run.call('project',name) or list(inspect(engine.tool_root,path))!=revision:
            raise ValueError('Проект изменился во время проверки.')
        if error:
            return 'Подтверждено',error+' Код не запускался.'
        tried.append(path)
    return 'Нужно уточнение',('Проверен синтаксис · '+', '.join(tried)+'. ' if tried else '')+'Укажи Python-файл и текст ошибки.'


def editor(engine,chat,name,progress,stop):
    from PySide6.QtCore import QProcess
    from .applications import installed
    if not engine.tool_root:
        raise ValueError('Выбери папку проекта.')
    run=Run(engine,progress,stop)
    identity=run.call('project',name)
    root=validate_root(engine.tool_root)
    path=root if root.name==name else root/name
    if not installed('code') or not engine.desktop or engine.access.preset in ('deny','read'):
        raise ValueError('Нет доступа к VS Code.')
    state=Checkpoint(engine,chat,'project-editor')
    if any(s['outcome']==UNKNOWN for s in state.data.get('steps',())):
        return 'Нужна сверка','Предыдущий запуск не подтверждён. Повтор остановлен.'
    ctl=engine.desktop.controller
    with ctl.action('Открыть папку проекта в VS Code · '+name,stop,confirm=True,app='code') as check:
        check()
        if run.call('project',name)!=identity:
            raise ValueError('Папка изменилась.')
        def visible():
            return any(w.get('app') in ('VS Code','code') and name in w.get('title','').split(' - ')
                       for w in engine.desktop.windows.list())
        if visible():
            return 'Подтверждено','Окно проекта уже есть.'
        state.start('editor',source_revision=identity)
        state.begin('editor',True,project=name)
        check()
        ok,_=QProcess.startDetached('/usr/bin/code',['--disable-extensions','--new-window',str(path)])
        if not ok:
            state.finish(FAILURE,'failed')
            raise ValueError('Не удалось передать папку редактору.')
        for _ in range(25):
            check()
            if visible():
                state.finish(SUCCESS,'done',window=True)
                return 'Подтверждено','KWin подтвердил окно проекта.'
            ctl.stop.wait(.2)
        state.finish(UNKNOWN,'unknown')
        return 'Нужна сверка','Папка передана. Окно не подтверждено.'


def dispatch(engine,req,progress,cancelled):
    clauses=re.split(r',? (?:и )?параллельно ',req.text.strip(' .!?'),flags=re.I)
    if len(clauses)!=2:
        return
    local,remote=clauses
    project=PROJECT.fullmatch(local)
    attached=re.fullmatch(r'(?:прочитай|покажи|изучи) (?:вложения|документы)',local,re.I)
    if not (project or attached):
        return
    search=SEARCH.fullmatch(remote)
    topic=next((x for x in PUBLIC if search and search[1].casefold()==x.casefold()),None)
    if not topic or not engine.access or bool(attached)!=bool(req.attachments):
        engine.outcome='waiting'
        return 'Уточни публичное название технологии и локальный источник. Ничего не отправлено.'
    if engine.access.preset=='deny':
        raise ValueError('Инструменты запрещены.')
    key=engine.folder,req.chat,engine.tool_root
    def network(stop):
        from .web import answer
        public=SimpleNamespace(access=engine.access,web_sources={},outcome='unavailable')
        old=engine.web_sources.get(key)
        if old:
            old[4].active=False
        result=answer(public,key,'Найди документацию '+topic,progress,stop)
        if stop():
            raise InterruptedError
        if key in public.web_sources:
            engine.web_sources[key]=public.web_sources[key]
        return ('Подтверждено' if public.outcome=='ok' else 'Неполный результат'),result
    def inspect_local(stop):
        if project:
            if not engine.tool_root:
                raise ValueError('Выбери папку проекта.')
            return analyze(engine,project[2],search[2],progress,stop)
        from .documents import documents
        from .provenance import revision
        before=revision(req.attachments)
        groups=documents(req.attachments,local,engine.folder/'documents.sqlite3',stop,progress)
        if before!=revision(req.attachments) or stop():
            raise InterruptedError
        return 'Подтверждено','\n'.join(f'{Path(name).name} · {label}\n{body[:900]}' for
                                            name,rows,_ in groups for label,body in rows[:1])
    jobs={'Поиск':network,'Исходники' if project else 'Документы':inspect_local}
    launch=project and project[1].casefold()=='открой' and project[3]
    tasks=engine.tasks=Tasks([*jobs,*(['Редактор'] if launch else [])])
    tasks.scope=(engine.folder,req.chat)
    progress('','Параллельные задачи · Ctrl+Shift+J')
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='LunaRead') as pool:
        futures={name:pool.submit(tasks.execute,name,fn,cancelled) for name,fn in jobs.items()}
        results={}
        if launch:
            results['Редактор']=tasks.execute('Редактор',lambda stop:editor(engine,req.chat,project[2],progress,stop),cancelled)
        for name,future in futures.items():
            results[name]=future.result()
    if cancelled():
        raise InterruptedError
    if any(state!='Подтверждено' for state,_ in results.values()):
        engine.outcome='partial' if any(state=='Подтверждено' for state,_ in results.values()) else 'unavailable'
    return '\n\n'.join(f'{name} · {state}\n{text}' for name,(state,text) in results.items())
