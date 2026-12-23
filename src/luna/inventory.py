"""Desktop metadata only. Walk directory descriptors under the existing file capability."""
from datetime import datetime
from collections import OrderedDict
from functools import lru_cache
import mimetypes
import os
from pathlib import Path
import re
import stat

from PySide6.QtCore import QStandardPaths
from .file_tools import components, directory, directory_root, validate_root


@lru_cache(maxsize=512)
def metadata(name,is_dir,size,mtime_ns):
    kind = 'папка' if is_dir else (mimetypes.guess_type(name)[0] or 'файл')+f' · {size} Б'
    stamp = datetime.fromtimestamp(mtime_ns/1e9).strftime('%d.%m.%Y %H:%M')
    return f' · {kind} · {stamp}'


class DesktopInventory:
    def __init__(self, engine):
        self.engine = engine
        self.names = OrderedDict()
        self.root = Path(QStandardPaths.writableLocation(QStandardPaths.DesktopLocation))

    def list(self, question, cancelled, overview=False):
        e = self.engine
        if not e.tool_root or Path(e.tool_root) != self.root:
            raise ValueError('Выбери «Рабочий стол» в разделе «Инструменты → Файлы».')
        root = validate_root(self.root)
        sub = re.search(r'(?i)\b(?:в папке|из папки|содержимое папки|покажи папку)\s+(.+)', question)
        names = components(sub[1].strip(' «»"?!')) if sub and not overview else []
        q = question.casefold()
        folder = re.search(r'\b(?:есть ли (?:у меня )?папка|найди папку)\s+(.+)',q)
        ext = None if overview else re.search(r'\b([a-z0-9]{1,10})[- ]файл',q)
        term = re.search(r'\b(?:по названию|с именем|найди файл(?: по названию| с именем)?)\s+(.+)',q)
        search = None if overview else (folder or term)
        needle = search[1].strip(' «»"?!') if search else ''
        recursive = bool(ext or search) and not overview
        dirs = not overview and (folder or 'проект' in q or ('папки' in q and 'файл' not in q and not sub))
        files = not overview and not dirs and ('файл' in q and 'папк' not in q or ext)
        action = 'search_files' if recursive else 'list_directory'
        with directory_root(root) as base:
            if not e.access.allows(root,action) and not e.approve(
                    'Список рабочего стола',str(root.joinpath(*names)),
                    'Имена, размеры и даты без чтения содержимого.'+(' Включая подпапки.' if recursive else '')):
                raise ValueError('Нет разрешения на список файлов.')
            with directory_root(root) as current:
                if not os.path.samestat(os.fstat(base),os.fstat(current)):
                    raise ValueError('Папка изменилась.')
            rows, remaining, skipped = [], 5000, False

            def version(fd):
                s = os.fstat(fd)
                return s.st_dev,s.st_ino,s.st_ctime_ns,s.st_mtime_ns

            def candidates(fd):
                # Cache only names and traversal positions. Every returned file is
                # re-statted without following links, including on identical searches.
                key = version(fd),needle,recursive
                if key in self.names:
                    self.names.move_to_end(key)
                    yield from self.names[key]
                    return
                found = []
                pos = 0
                budget = remaining
                with os.scandir(fd) as entries:
                    for pos,item in enumerate(entries,1):
                        if cancelled():
                            raise InterruptedError
                        if pos>budget:
                            break
                        name = item.name
                        try:
                            if needle not in name.casefold() and not (recursive and item.is_dir(follow_symlinks=False)):
                                continue
                            components(name)
                        except ValueError:
                            continue
                        found.append((pos,name))
                    found.append((pos,None))
                if pos<=budget and key[0]==version(fd) and len(needle)<=256:
                    self.names[key] = tuple(found)
                    while len(self.names)>32 or sum(map(len,self.names.values()))>6000:
                        self.names.popitem(last=False)
                yield from found

            def walk(fd, prefix, depth):
                nonlocal remaining, skipped
                last = 0
                for pos,name in candidates(fd):
                    if cancelled():
                        raise InterruptedError
                    remaining -= pos-last
                    last = pos
                    if remaining<0 or len(rows)>=100:
                        skipped = True
                        return
                    if name is None:
                        break
                    try:
                        info = os.stat(name,dir_fd=fd,follow_symlinks=False)
                        is_dir = stat.S_ISDIR(info.st_mode)
                        if is_dir and recursive and depth<8:
                            with directory(fd,[name]) as child:
                                walk(child,prefix+name+'/',depth+1)
                        if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1):
                            continue
                        if (dirs and not is_dir) or (files and is_dir) or needle not in name.casefold():
                            continue
                        if folder and q.startswith('есть ли') and needle!=name.casefold():
                            continue
                        if ext and Path(name).suffix.casefold()!='.'+ext[1]:
                            continue
                        if len(rows)>=100:
                            skipped = True
                            return
                        suffix = '' if overview else metadata(name,is_dir,info.st_size,info.st_mtime_ns)
                        rows.append(prefix+name+('/' if is_dir else '')+suffix)
                    except OSError:
                        skipped = True
            with directory(base,names) as fd:
                walk(fd,'',0)
        e.access.record('Список рабочего стола',str(root),'Выполнено')
        title = 'Папки (возможные проекты)' if dirs and 'проект' in q else 'Файловая система'
        return title+' · '+str(root.joinpath(*names))+'\n'+('\n'.join(sorted(rows,key=str.casefold)) or 'Совпадений нет.')+(
            '\nЧасть элементов пропущена или достигнут лимит.' if skipped else '')
