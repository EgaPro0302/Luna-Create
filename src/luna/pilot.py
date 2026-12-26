"""Closed registry for explicit requests. No handler accepts shell or model output."""
from dataclasses import dataclass
import os
from pathlib import Path
from time import monotonic

from .file_tools import DestinationExists, copy_document, inspect, validate_root, directory_root, directory, components
from .task_state import Checkpoint, SUCCESS, FAILURE, UNKNOWN


@dataclass(frozen=True)
class ToolSpec:
    name: str
    purpose: str
    arguments: tuple
    output: type
    rights: tuple
    handler: object
    verify: object
    scope: str = 'project'
    effect: bool = False
    timeout: int = 30
    version: int = 1

    @property
    def retries(self):
        return 0  # Even safe steps resume only on a user request.


def registry(specs):
    tools={}
    for spec in specs:
        if (not isinstance(spec,ToolSpec) or type(spec.version)!=int or spec.version!=1
                or spec.name in tools or not callable(spec.handler) or not callable(spec.verify)):
            raise ValueError('Неизвестная версия или конфликт инструмента.')
        tools[spec.name]=spec
    return tools


def plan(steps):
    seen=set()
    if not 1<=len(steps)<=12:
        raise ValueError('Недопустимая длина плана.')
    for name,dependencies in steps:
        if name not in TOOLS or name in seen or not set(dependencies)<=seen:
            raise ValueError('Неизвестный инструмент, цикл или пропущенная зависимость.')
        seen.add(name)
    return tuple(steps)


def project(run,name):
    root=validate_root(run.e.tool_root)
    prefix=[] if root.name==name else components(name)
    try:
        with directory_root(root) as base,directory(base,prefix) as fd:
            info=os.fstat(fd)
            return [info.st_dev,info.st_ino]
    except OSError as exc:
        raise ValueError('Выбери точное имя папки проекта, например Luna-Create вместо Luna.') from exc


def read(run,name,file):
    from .review import prepare
    class Request:
        def groups(self):
            return None,name,file,''
    path,code,_,revision=prepare(run.e,Request(),run.progress,run.cancelled)
    return str(path.relative_to(run.e.tool_root)),code,list(revision)


def editor_installed():
    return os.access('/usr/bin/code',os.X_OK)


def editor(run,path,rev):
    def unchanged():
        run.check()
        if list(inspect(run.e.tool_root,path))!=rev:
            raise ValueError('Версия исходника изменилась.')
    if not editor_installed():
        raise ValueError('VS Code недоступен. Можно изучить исходник без редактора.')
    run.e.desktop.controller.open_code(Path(run.e.tool_root)/path,unchanged,run.cancelled)
    unchanged()
    return run.e.desktop.windows.active(run.e.desktop.windows.list()) or {}


def launch(run):
    run.e.desktop.controller.launch('code',run.cancelled)
    items=[w for w in run.e.desktop.windows.list() if w['app']=='VS Code']
    return items[0] if len(items)==1 else {}


def switch(run,action,before):
    if action not in ('alt-tab','alt-shift-tab'):
        raise ValueError('Неподдерживаемое переключение.')
    run.e.desktop.controller.remote(action,run.cancelled,expected=before)
    return run.e.desktop.windows.active(run.e.desktop.windows.list()) or {}


def copy(run,src,dst,expected):
    return copy_document(run.e,src,dst,run.cancelled,run.progress,expected=expected)


def verified_copy(run,args,value):
    receipt=run.e.receipt
    return bool(receipt and receipt.request_id==run.e.request_id and receipt.path==args[1]
                and receipt.revision==inspect(run.e.tool_root,args[1]))


TOOLS=registry((
    ToolSpec('project','Проверить корень',(str,),list,('search_files',),project,
             lambda r,a,v: v==project(r,*a)),
    ToolSpec('read','Найти и прочитать исходник',(str,str),tuple,('search_files','read_file'),read,
             lambda r,a,v: list(inspect(r.e.tool_root,v[0]))==v[2]),
    ToolSpec('editor','Открыть выбранный исходник',(str,list),dict,('read_file',),editor,
             lambda r,a,v: v.get('app')=='VS Code' and v['title'].split(' - ',1)[0].strip('● ')==Path(a[0]).name,
             effect=True),
    ToolSpec('copy','Создать проверенную копию',(str,str,list),str,('read_file','create_file'),copy,verified_copy,effect=True),
    ToolSpec('windows','Получить окна',(),list,(),lambda r:r.e.desktop.windows.list(),
             lambda r,a,v:len({w['id'] for w in v})==len(v),'KWin'),
    ToolSpec('active','Проверить фокус',(),dict,(),
             lambda r:r.e.desktop.windows.active(r.e.desktop.windows.list()) or {},
             lambda r,a,v:not v or bool(v.get('active') and v.get('id')),'KWin'),
    ToolSpec('launch','Открыть VS Code',(),dict,(),launch,
             lambda r,a,v:bool(v.get('id') and v.get('app')=='VS Code'),'KWin',True,20),
    ToolSpec('switch','Одно переключение',(str,str),dict,(),switch,
             lambda r,a,v:bool(v.get('active') and v.get('id') and v['id']!=a[1]),'KWin',True,110),
))


class Run:
    def __init__(self,e,progress,cancelled):
        self.e,self.progress,self.cancelled=e,progress,cancelled
        self.generation=e.access.generation
        self.root=e.tool_root
        self.deadline=monotonic()+120
        self.count=0

    def check(self):
        if self.cancelled():
            raise InterruptedError
        if monotonic()>self.deadline:
            raise ValueError('Истекло время задачи.')
        if self.e.access.generation!=self.generation or self.root!=self.e.tool_root or self.e.access.preset=='deny':
            raise ValueError('Изменился доступ. Повтори запрос.')

    def call(self,name,*args):
        self.check()
        self.count+=1
        spec=TOOLS.get(name)
        if not spec or self.count>12 or tuple(map(type,args))!=spec.arguments:
            raise ValueError('Недопустимый шаг или превышен лимит.')
        if (spec.scope=='KWin' or name=='editor') and not self.e.desktop:
            raise ValueError('KWin недоступен.')
        def allowed():
            if not all(self.e.access.allows(self.root,tool) for tool in spec.rights):
                raise ValueError('Недостаточно прав для шага «'+spec.purpose+'».')
        allowed()
        self.progress('',spec.purpose)
        self.check()
        allowed()
        start=monotonic()
        value=spec.handler(self,*args)
        self.check()
        allowed()
        if monotonic()-start>spec.timeout or type(value)!=spec.output or not spec.verify(self,args,value):
            raise ValueError('Не удалось подтвердить шаг «'+spec.purpose+'».')
        return value


def windows(run):
    plan([('windows',()),('active',('windows',))])
    items=run.call('windows')
    focus=run.call('active')
    if (len([w for w in items if w['active']])>1 or
            (run.e.desktop.windows.active(items) or {}).get('id')!=focus.get('id')):
        raise ValueError('Активное окно изменилось. Повтори обзор.')
    run.check()
    return run.e.desktop.windows.format(items,compact=True)


def observe(run,cp):
    """Never infer authorship from equality. No effect handler on this path."""
    step=cp.data['steps'][-1]
    target=step['target']
    if step['tool']=='copy':
        root=validate_root(run.root)
        if str(root)!=target['root'] or not run.e.access.allows(root,'read_file'):
            raise ValueError('Для сверки нужен прежний доступ к оригиналу и копии.')
        run.check()
        try:
            now=list(inspect(root,target['dst']))
        except (OSError,ValueError):
            return 'Не удалось проверить назначение. Повторного копирования не было.'
        if step['outcome']==SUCCESS and now==step['evidence']['revision']:
            return 'Сохранённая ревизия проверенной копии совпадает.'
        return 'Файл назначения существует. Авторство копии не подтверждено. Проверь файл вручную.'
    if step['tool']=='launch':
        exists=any(w['app']=='VS Code' for w in run.call('windows'))
        return ('Окно VS Code найдено.' if exists else 'Окно VS Code не найдено.')+' Повторного запуска не было.'
    active=run.call('active')
    changed=bool(active and active['id']!=target['before'])
    return ('Фокус изменился.' if changed else 'Смена фокуса не подтверждена.')+' Повторного ввода не было.'


def effect(run,chat,name,*args):
    cp=Checkpoint(run.e,chat,'effect')
    if cp.data.get('status')!='acknowledged' and cp.data.get('steps') and cp.data['steps'][-1]['outcome']==UNKNOWN:
        raise ValueError(observe(run,cp)+' После сверки скажи «Заверши проверку действия».')
    if name=='copy':
        root=validate_root(run.root)
        if not all(run.e.access.allows(root,t) for t in TOOLS[name].rights):
            raise ValueError('Для копирования нужны чтение и запись.')
        target=dict(root=str(root),src=args[0],dst=args[1],source=list(inspect(root,args[0])))
        args=(*args,target['source'])
    elif name=='launch':
        target=dict(app='code')
    else:
        before=run.call('active')
        if not before:
            raise ValueError('Не удалось подтвердить активное окно.')
        target=dict(before=before['id'],action=args[0])
        args=(*args,before['id'])
    cp.start(name)
    cp.begin(name,True,**target)
    try:
        result=run.call(name,*args)
    except (ValueError,OSError,InterruptedError) as exc:
        cp.finish(FAILURE if isinstance(exc,DestinationExists) else UNKNOWN,'paused',error=type(exc).__name__)
        raise
    if name=='copy':
        cp.finish(SUCCESS,'completed',revision=list(run.e.receipt.revision))
        return result
    if name=='launch':
        cp.finish(SUCCESS,'completed',window=result['id'])
        return 'Окно VS Code найдено.'
    cp.finish(SUCCESS,'completed',active=result['id'])
    return 'Активно · '+result['app']
