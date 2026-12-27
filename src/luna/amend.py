"""Small, explicit edits. Model-generated requests never enter here."""
import ast
import os
import re
from .file_tools import (components,directory,directory_root,regular,snapshot,stamp,
                         publish,validate_root,inspect)
from .task_state import Checkpoint,SUCCESS
from .tools import run_file


def apply_literal(e,chat,m,cancelled):
    from .pilot import Run
    state=Checkpoint(e,chat,'review')
    name,old,new=m.groups()
    root=validate_root(e.tool_root)
    if str(root)!=state.data.get('root') or not state.data.get('artifacts'):
        raise ValueError('Сначала выполни обзор проекта в этом чате.')
    generation=e.access.generation
    def guard():
        if cancelled():
            raise InterruptedError
        if generation!=e.access.generation or not all(e.access.allows(root,t) for t in ('search_files','read_file','write_file')):
            raise ValueError('Для правки нужны права на поиск, чтение и запись.')
    guard()
    path,source,rev=Run(e,lambda *_:None,cancelled).call('read',state.data['project'],name)
    if state.data['artifacts'].get(path)!=rev or state.data['steps'][-1].get('effect'):
        raise ValueError('Повтори обзор перед изменением.')
    def matches(code,word):
        try:
            return [n.value for n in ast.walk(ast.parse(code)) if isinstance(n,ast.Return)
                    and isinstance(n.value,ast.Constant) and n.value.value==word]
        except SyntaxError:
            raise ValueError('Исходник не разобран. Правка отменена.')
    candidates=matches(source,old)
    if len(candidates)!=1 or old==new:
        raise ValueError('Нужен один точный строковый return и новое значение.')
    node=candidates[0]
    lines=source.encode().splitlines(keepends=True)
    if node.end_lineno!=node.lineno:
        raise ValueError('Многострочный литерал не поддерживается.')
    line=lines[node.lineno-1]
    lines[node.lineno-1]=line[:node.col_offset]+repr(new).encode()+line[node.end_col_offset:]
    updated=b''.join(lines)
    if len(matches(updated.decode(),new))!=len(matches(source,new))+1:
        raise ValueError('Проверка правки не пройдена.')
    if not e.approve('Правка исходника',str(root/path),f'Строка {node.lineno} · return {old!r} → return {new!r}'):
        raise ValueError('Правка отменена.')
    guard()
    parts=components(path)
    state.begin('replace-return',True,module=name,line=node.lineno)
    with directory_root(root) as base,directory(base,parts[:-1]) as fd:
        info=regular(fd,parts[-1])
        if list(stamp(info))!=rev or snapshot(fd,parts[-1],info)!=source.encode():
            raise ValueError('Исходник изменился.')
        guard()
        publish(fd,parts[-1],updated,info)
        os.fsync(fd)
        current=regular(fd,parts[-1])
        if snapshot(fd,parts[-1],current)!=updated or stamp(current)!=inspect(root,path):
            raise ValueError('Результат не подтверждён. Повтори обзор.')
    state.finish(SUCCESS,'completed')
    return f'{path}:{node.lineno} · изменение проверено на диске. Код не запускался.'


def edit(e,chat,text,cancelled,progress):
    q=text.strip(' .!?')
    editor=re.fullmatch(r'(открой (?:VS Code|ви эс код)) на ([\w-]{1,80}\.(?:go|py|rs|js|ts|cpp|h|md|txt)) в проекте ([\w-]{1,64})',q,re.I)
    if editor:
        from .review import prepare
        if not e.access or not e.tool_root:
            raise ValueError('Выбери папку проектов и разреши чтение.')
        class Target:
            def groups(self):
                return editor[1],editor[3],editor[2],''
        path,_,_,_=prepare(e,Target(),progress,cancelled)
        return f'Путь передан VS Code · {path.relative_to(e.tool_root)}. KWin подтвердил имя в заголовке. Полный путь активной вкладки не проверен.'
    source=re.fullmatch(r'в проверенном файле ([\w-]{1,64}\.py) замени return «([\w-]{1,64})» на «([\w-]{1,64})»',q,re.I)
    line=re.fullmatch(r'замени (?:в н[её]м )?(первую|вторую|третью|четв[её]ртую|пятую|\d{1,4}) строку на «([^\r\n]{1,600})»',q,re.I)
    rename=re.fullmatch(r'переименуй (?:его|файл) в ([\w -]{1,80}\.(?:txt|md|log|csv))',q,re.I)
    if not (line or source or rename):
        return
    if not e.access or not e.tool_root or e.access.preset in ('read','deny'):
        raise ValueError('Нет доступа к записи.')
    if source:
        return apply_literal(e,chat,source,cancelled)
    key=(e.folder,chat,e.tool_root)
    item=e.receipts.get(key)
    if not item or item.root!=validate_root(e.tool_root):
        raise ValueError('Сначала выбери точный файл в этом диалоге.')
    generation=e.access.generation
    def guard():
        if cancelled():
            raise InterruptedError
        if e.access.generation!=generation or e.access.preset in ('deny','read'):
            raise ValueError('Права изменились. Повтори действие.')
    if rename:
        captured=[]
        try:
            result=run_file(e,'rename_file',item.path,rename[1],cancelled,progress,
                            revision=item.revision,observed=captured.append,review=True,plan_guard=guard)
        except FileExistsError:
            raise ValueError('Имя уже занято.')
        e.receipts[key]=captured[0]
        e.last_files[key]=captured[0].path
        return result
    if not item.path.lower().endswith(('.txt','.md','.log','.csv')):
        raise ValueError('Нужен текстовый файл.')
    raw=run_file(e,'read_file',item.path,'',cancelled,progress,revision=item.revision)
    ordinal=line[1].casefold().replace('ё','е')
    number=int(ordinal) if ordinal.isdecimal() else 'первую вторую третью четвертую пятую'.split().index(ordinal)+1
    rows=raw.splitlines(keepends=True)
    if not 1<=number<=len(rows):
        raise ValueError(f'В файле строк — {len(rows)}.')
    row=rows[number-1]
    rows[number-1]=line[2]+row[len(row.rstrip('\r\n')):]
    run_file(e,'write_file',item.path,''.join(rows),cancelled,progress,expected=raw.encode(),
             revision=item.revision,review=True,plan_guard=guard)
    e.receipts[key]=e.receipt
    return f'{item.path} · строка {number} заменена. Содержимое проверено.'
