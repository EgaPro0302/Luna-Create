"""Stored references never confer permission. No preview is stored in history."""
import os
from pathlib import Path
import re
from PySide6.QtCore import QProcess
from .file_tools import components, directory, directory_root, regular, stamp, Receipt, TEXT
from .documents import DOCUMENTS as FORMATS


def checked(engine, item, preview=False):
    try:
        return _checked(engine,item,preview)
    except OSError as exc:
        raise ValueError('Документ недоступен. Проверь его имя и расположение.') from exc


def preview_text(engine,item):
    return _checked(engine,item,True,expanded=True)


def _checked(engine,item,preview,expanded=False):
    if (not engine.tool_root or Path(engine.tool_root)!=item.root or not engine.access
            or not engine.access.allows(item.root,'read_file')):
        raise ValueError('Нет доступа к документу.')
    parts = components(item.path)
    if Path(item.path).suffix.casefold() not in (TEXT if preview else FORMATS):
        raise ValueError('Тип документа не поддерживается.')
    with directory_root(item.root) as base, directory(base,parts[:-1]) as fd:
        info = regular(fd,parts[-1])
        if stamp(info)!=item.revision or info.st_mode & 0o111:
            raise ValueError('Предыдущая версия или исполняемый файл. Проверь документ заново.')
        if preview:
            with os.fdopen(os.open(parts[-1],os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY,dir_fd=fd),'rb') as stream:
                raw = stream.read(65537 if expanded else 1025)
                if stamp(os.fstat(stream.fileno()))!=item.revision:
                    raise ValueError('Версия файла изменилась.')
            if expanded:
                if len(raw)>65536:
                    raise ValueError('Предпросмотр ограничен 64 КиБ. Открой документ в редакторе.')
                try:
                    return raw.decode('utf-8-sig')
                except UnicodeDecodeError as exc:
                    raise ValueError('Для просмотра нужен текст UTF-8.') from exc
            text = raw[:1024].decode('utf-8','ignore')
            text = '\n'.join(text.splitlines())
            short = '\n'.join(text.splitlines()[:4])[:240]
            return short+('…' if len(raw)>1024 or len(short)<len(text.rstrip()) else '')


def open_document(engine,item,cancelled=lambda:False):
    if not engine.access or engine.access.preset in ('deny','read'):
        raise ValueError('Открытие запрещено настройками доступа.')
    generation=engine.access.generation
    checked(engine,item)
    if engine.access.decision('control',task=getattr(engine,'request_id',''),consume=True) is False:
        raise ValueError('Открытие запрещено в матрице прав.')
    if cancelled() or engine.access.generation!=generation:
        raise InterruptedError
    engine.effect_requested=True
    started,_ = QProcess.startDetached('/usr/bin/xdg-open',[str(item.root/item.path)])
    if not started:
        raise ValueError('Не удалось передать файл приложению. Проверь приложение по умолчанию.')
    return 'Запрос на открытие передан · '+item.path


def opening(engine,key,question,cancelled):
    match = re.fullmatch(r'(?:а )?(?:теперь )?открой(?: файл)?(?: (.+?))?[.!]?',question.strip(),re.I)
    if not match or re.search(r'\bне\b',question,re.I):
        return
    name = match[1] or 'его'
    if name.startswith('«') and name.endswith('»') or name.startswith('"') and name.endswith('"'):
        name=name[1:-1]
    if name.casefold() in ('его','этот файл','документ','тот же файл'):
        item = engine.receipts.get(key)
        if not item or item.path!=engine.last_files.get(key):
            raise ValueError('Уточни, какой документ открыть.')
    elif name.casefold().endswith((' из них',' из списка',' из показанных',' из найденных')):
        from .selection import Listing,pinned,position
        listing = engine.selections.get(key)
        pick = position(name)
        if not isinstance(listing,Listing) or not pick or len(listing.shown[pick])!=1:
            raise ValueError('Уточни номер в показанном списке.')
        pinned(engine,listing,cancelled)
        item, = listing.shown[pick]
    elif re.fullmatch(r'(?:первый|второй|третий|четв[её]ртый|пятый|шестой|седьмой|восьмой|девятый|десятый|последний|\d{1,5}(?:-й)?)(?: файл| документ)?|(?:номер |№\s*)?\d{1,5}',name,re.I):
        from .selection import Listing,pinned,position
        listing = engine.selections.get(key)
        entries = pinned(engine,listing,cancelled)
        if isinstance(listing,Listing):
            entries = listing.shown
        pick = position(name)
        if not isinstance(entries,tuple) or not pick or len(entries[pick])!=1:
            raise ValueError('Уточни список файлов и номер.')
        item, = entries[pick]
    elif Path(name).suffix.casefold() in FORMATS:
        from .file_tools import inspect
        if not engine.tool_root or not engine.access or not engine.access.allows(engine.tool_root,'read_file'):
            raise ValueError('Нет доступа к документу.')
        item = Receipt(Path(engine.tool_root),name,inspect(engine.tool_root,name))
    else:
        return
    # Validate the selected receipt before dispatch. open_document repeats
    # the check immediately before asking the desktop to open the document.
    if cancelled():
        raise InterruptedError
    checked(engine,item)
    return open_document(engine,item,cancelled)
