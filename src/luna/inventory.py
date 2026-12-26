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
from .file_tools import natural_key, Receipt, stamp, components, directory, directory_root, validate_root


@lru_cache(maxsize=512)
def metadata(name,is_dir,size,mtime_ns):
    kind = 'папка' if is_dir else (mimetypes.guess_type(name)[0] or 'файл')+f' · {size} Б'
    stamp = datetime.fromtimestamp(mtime_ns/1e9).strftime('%d.%m.%Y %H:%M')
    return f' · {kind} · {stamp}'


def recent_request(question):
    return bool(re.fullmatch(r'(?:назови|покажи|перечисли) (?:\d+|два|три|четыре|пять|шесть|семь|восемь|девять|десять) последних (?:файла|файлов) на рабочем столе',
                             question.strip(' !?.'),re.I))


class DesktopInventory:
    def __init__(self, engine):
        self.engine = engine
        self.selection = ()
        self.pick = None
        self.once = None
        self.names = OrderedDict()
        self.root = Path(QStandardPaths.writableLocation(QStandardPaths.DesktopLocation))

    def list(self, question, cancelled, overview=False):
        self.query = question
        e = self.engine
        self.selection = ()
        self.pick = None
        if not e.tool_root or Path(e.tool_root) != self.root:
            raise ValueError('Выбери «Рабочий стол» в разделе «Настройки → Доступ».')
        root = validate_root(self.root)
        sub = re.search(r'(?i)\b(?:в папке|из папки|содержимое папки|покажи папку)\s+(.+)', question)
        names = components(sub[1].strip(' «»"?!')) if sub and not overview else []
        q = question.casefold()
        folder = re.search(r'\b(?:есть ли (?:у меня )?папка|найди папку|найди проект)\s+(.+)',q)
        ext = None if overview else re.search(r'\b([a-z][a-z0-9]{0,9})[- ]файл',q)
        term = re.search(r'\b(?:по названию|с именем|найди файл(?: по названию| с именем)?)\s+(.+)',q)
        if term and re.fullmatch(r'(?:№|номер)\s*\d+',term[1].strip(' !?.')):
            term = None
        search = None if overview else (folder or term)
        needle = search[1].strip(' «»"?!') if search else ''
        recursive = bool(ext or search) and not overview
        if term and 'подробн' in needle:
            needle = re.sub(r',? подробн\w*$','',needle)
        detail = bool(re.search(r'подробн|размер|дата|метаданн',q))
        dirs = not overview and (folder or 'проект' in q or ('папк' in q and 'файл' not in q and not sub or 'папок' in q))
        files = not overview and not dirs and ('файл' in q and ('папк' not in q or sub) or ext or term)
        action = 'search_files' if recursive else 'list_directory'
        if e.access.preset in ('read','deny') and not e.access.allows(root,action):
            raise ValueError('Нет разрешения на список файлов в этой папке.')
        with directory_root(root) as base:
            self.once = None if e.access.allows(root,action) else e.access.generation
            if self.once is not None and not e.approve(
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
                    if remaining<0:
                        skipped = True
                        return
                    if name is None:
                        break
                    try:
                        info = os.stat(name,dir_fd=fd,follow_symlinks=False)
                        is_dir = stat.S_ISDIR(info.st_mode)
                        if is_dir and recursive and depth>=8:
                            skipped = True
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
                        suffix = '' if overview or not detail else metadata(name,is_dir,info.st_size,info.st_mtime_ns)
                        rows.append((prefix+name,is_dir,stamp(info),suffix))
                    except OSError:
                        skipped = True
            with directory(base,names) as fd:
                walk(fd,'',0)
        e.access.record('Список рабочего стола',str(root),'Выполнено')
        from .selection import position
        rows.sort(key=lambda row:natural_key(row[0]))
        if overview and not re.search(r'какие файлы|какие папки|список|перечисли|подробн|все файлы',q):
            if skipped:
                return 'Не удалось проверить весь рабочий стол.'
            folders = sum(bool(row[1]) for row in rows)
            result = f'На рабочем столе файлов — {len(rows)-folders}, папок — {folders}.'
            if len(rows)==1:
                result += ' '+rows[0][0]
            return result
        if not overview and re.search(r'\b(?:сколько|количество)\b',q):
            if skipped:
                return 'Обход неполный. Точное количество неизвестно.'
            return str(len(rows))
        if 'измен' in q and 'последн' in q or recent_request(question):
            rows.sort(key=lambda row:-row[2][3])
            requested = position(q)
            if requested and requested.start is not None and requested.start < 0:
                pick = slice(0,-requested.start)
            else:
                pick = requested or slice(0,1)
        else:
            pick = position(q) if not overview and not search else None
        self.pick = pick
        if pick and skipped:
            return 'Обход неполный. Не могу подтвердить порядок.'
        compact = not (overview or detail or search or re.search(r'\b(?:все|весь|полный|перечисли|список|только)\b',q))
        full = re.search(r'\bвсе (?:файлы|папки)\b',q)
        limit = 5000 if full else 5 if compact and len(rows)>12 else 100
        shown = rows[pick] if pick else rows[:limit]
        if not skipped and not overview and all(not row[1] for row in rows):
            self.selection = tuple(Receipt(root,'/'.join(names+[name]),rev) for name,_,rev,_ in rows)
        if pick and not shown:
            return f'Такого номера нет. Всего в списке — {len(rows)}.'
        labels = [name+('/' if folder else '')+suffix for name,folder,_,suffix in shown]
        if overview or detail:
            title = 'Файловая система · '+str(root.joinpath(*names))+'\n'
        elif dirs and 'проект' in q:
            title = 'Папки (возможные проекты)\n'
        else:
            title = ''
        if not title and not pick and files and not skipped and 1<=len(labels)<=12 and 'только' not in q and not full:
            n = len(labels)
            if recursive or names:
                title = 'Найдено'
            else:
                title = 'На рабочем столе'
            unit = 'файл' if n==1 else 'файла' if n<=4 else 'файлов'
            names_text = ', '.join(labels[:-1])+' и '+labels[-1] if n>1 else labels[0]
            result = f'{title} {n} {unit} — '+names_text
            if term and n>1:
                result += '\nКакой файл нужен?'
            return result
        result = title+('\n'.join(labels) or 'Совпадений нет.')
        if not skipped and limit==5 and not pick:
            return f'Всего — {len(rows)}. Первые пять по имени\n'+result+'\nДля полного списка скажи «Покажи все файлы на рабочем столе».'
        if skipped or len(rows)>limit and not pick:
            result += '\nПоказана часть результатов.'
        return result
