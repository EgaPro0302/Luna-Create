"""One checked example, written to disk without automation of editor buffers."""
import os
import re
from pathlib import Path
from .file_tools import components,directory_root,directory,stamp,regular
from .tools import run_file
from .cards import open_document

GO='package main\n\nimport "fmt"\n\nfunc main() {\n\tfmt.Println("Привет, мир!")\n}\n'
REQUEST=re.compile(r'(?:луна,? )?(открой|создай и открой) файл (?:«([^»]+)»|"([^"]+)"|([\w ./()-]+?))'
                   r',? и (?:напиши|запиши) (?:туда|в него) (?:самую )?простую программу на (?:go|го|golang)',re.I)


def locate(root,name,cancelled):
    parts=components(name)
    found=[]
    budget=5000
    def visit(fd,prefix,depth):
        nonlocal budget
        before=stamp(os.fstat(fd))
        with os.scandir(fd) as rows:
            for row in rows:
                if cancelled():
                    raise InterruptedError
                budget-=1
                if budget<0 or depth>8:
                    raise ValueError('Обход неполный. Укажи относительный путь.')
                if row.name.startswith('.'):
                    continue
                if row.name.casefold()==name.casefold():
                    found.append((prefix+row.name,stamp(regular(fd,row.name))))
                elif row.is_dir(follow_symlinks=False):
                    with directory(fd,[row.name]) as child:
                        visit(child,prefix+row.name+'/',depth+1)
        if stamp(os.fstat(fd))!=before:
            raise ValueError('Каталог изменился. Повтори запрос.')
    with directory_root(root) as base:
        if len(parts)>1:
            with directory(base,parts[:-1]) as fd:
                try:
                    found.append((name,stamp(regular(fd,parts[-1]))))
                except FileNotFoundError:
                    pass
        else:
            visit(base,'',0)
    return found


def handle(e,key,q,cancelled,progress):
    q=q.strip(' !?.')
    pending=e.pending_order or {}
    pending=pending if pending.get('order')=='example' else {}
    match=REQUEST.fullmatch(q)
    read=q.casefold() in ('прочитай, что получилось','прочитай что получилось','прочитай результат')
    if not (match or pending or read):
        return
    if pending:
        e.pending_order=None
    root=e.tool_root
    if not root or not e.access or not e.access.allows(root,'read_file'):
        raise ValueError('Выбери папку и разреши чтение.')
    if read:
        item=e.receipts.get(key)
        if not item or item.path!=e.last_files.get(key):
            raise ValueError('Уточни документ для чтения.')
        return run_file(e,'read_file',item.path,'',cancelled,progress,revision=item.revision) or 'Файл пуст.'
    action='write_file'
    generation=e.access.generation
    def wait(message,**data):
        e.order_prompts[key]=dict(order='example',generation=generation,**data)
        e.outcome='waiting'
        return message
    if match:
        name=next(x for x in match.groups()[1:] if x)
        if Path(name).suffix.lower() not in ('.txt','.md') or not e.access.allows(root,'search_files'):
            raise ValueError('Выбери TXT или MD и разреши поиск в папке.')
        try:
            choices=locate(Path(root),name,cancelled)
        except OSError as exc:
            raise ValueError('Обход неполный. Укажи точный путь к файлу.') from exc
        if not choices:
            if not match[1].casefold().startswith('создай'):
                return wait('Документ не найден. Создать '+name+'?',create=name)
            action='create_file'
            rev=None
        elif len(choices)>1:
            return wait('Укажи путь из списка.\n'+'\n'.join(x for x,_ in choices),choices=dict(choices))
        else:
            name,rev=choices[0]
    else:
        if generation!=pending['generation']:
            raise ValueError('Права изменились. Повтори запрос.')
        if q.casefold() in ('отмена','нет','стоп'):
            e.outcome='cancelled'
            return 'Запись отменена.'
        if pending.get('create') and q.casefold() in ('да','создай'):
            name,rev,action=pending['create'],None,'create_file'
        elif q in pending.get('choices',{}):
            name,rev=q,pending['choices'][q]
        elif 'revision' in pending and q.casefold() in ('добавь','добавить','замени','заменить'):
            name,rev=pending['name'],pending['revision']
            action='append_file' if q.lower().startswith('добав') else 'write_file'
        else:
            e.outcome='waiting'
            return 'Запись не подтверждена. Повтори команду с точным путём.'
    if rev and rev[2] and 'revision' not in pending:
        return wait(name+' не пуст. Добавить в конец или заменить содержимое?',name=name,revision=rev)
    if generation!=e.access.generation or not e.access.allows(root,action):
        raise ValueError('Нет разрешения на запись.')
    run_file(e,action,name,GO,cancelled,progress,revision=rev,line=True)
    item=e.receipt
    if not item or item.path!=name or item.request_id!=e.request_id:
        e.outcome='unknown'
        return 'Запись не подтверждена. Проверь файл перед повтором.'
    e.receipts[key]=item
    e.last_files[key]=name
    e.selections.pop(key,None)
    message='Запись проверена на диске · '+name+'\n'
    if not cancelled() and generation==e.access.generation and e.access.preset=='custom':
        try:
            delivery=open_document(e,item,cancelled)
            e.outcome='sent'
            return message+delivery
        except (OSError,ValueError):
            pass
    e.outcome='partial'
    return message+'Передача редактору не подтверждена.'
