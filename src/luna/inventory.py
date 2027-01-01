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

    def list(self, question, cancelled, overview=False, *, objects=False):
        from .desk_query import parse
        from uuid import uuid4
        spec = parse(question)
        self.trace = trace = dict(id=uuid4().hex,route='inventory',scope='desktop',seen=0,
                                  accepted=0,complete=False,reason='access',order='name',
                                  unsafe=0,filtered=0,extension=spec.extension)
        self.shown = ()
        self.labels = self.displayed = ()
        self.query = question
        e = self.engine
        self.selection = ()
        self.pick = None
        if not e.tool_root or Path(e.tool_root) != self.root:
            raise ValueError('Выбери «Рабочий стол» в разделе «Настройки → Доступ».')
        try:
            root = validate_root(self.root)
        except FileNotFoundError as exc:
            raise ValueError('Папка рабочего стола не найдена. Проверь путь в «Настройки → Доступ».') from exc
        sub = re.search(r'(?i)\b(?:в папке|из папки|содержимое папки|покажи папку)\s+(.+)', question)
        names = []
        q = question.casefold()
        folder = re.search(r'\b(?:есть ли (?:у меня )?папка|найди папку|найди проект)\s+(.+)',q)
        ext = '' if overview else spec.extension
        term = re.search(r'\b(?:по названию|с именем|найди файл(?: по названию| с именем)?)\s+(.+)',q)
        if term and re.fullmatch(r'(?:№|номер)\s*\d+',term[1].strip(' !?.')):
            term = None
        search = None if overview else (folder or term)
        needle = search[1].strip(' «»"?!') if search else ''
        if spec.deep and spec.shallow:
            raise ValueError('Считать только в этой папке или включить подпапки?')
        recursive = not overview and not spec.shallow and (spec.deep or bool(search))
        if sub and not overview:
            names = components(re.split(r',| включая | без подпапок| с подпапками| на рабочем столе',sub[1],flags=re.I)[0].strip(' «»"?!'))
        if 'в этой папке' in q and not sub and not re.search('стол',q):
            raise ValueError('Укажи имя папки на рабочем столе.')
        if term and 'подробн' in needle:
            needle = re.sub(r',? подробн\w*$','',needle)
        detail = bool(re.search(r'подробн|размер|дата|метаданн',q))
        unit = re.sub(r'подпап\w*|вложенных папках|в этой папке','',q)
        dirs = not overview and not ext and (folder or 'проект' in q or
            not sub and 'файл' not in unit and re.search(r'папк|папок',unit))
        launchers = not overview and not search and not ext and bool(re.search(r'\bярлык(?:и|ов)\b',q))
        files = not overview and not dirs and ('файл' in q and ('папк' not in unit or sub) or ext or term)
        if launchers and (dirs or files):
            dirs = files = launchers = False
        totals = dict(file=0,folder=0,launcher=0,link=0)
        action = 'search_files' if recursive else 'list_directory'
        trace.update(operation=action,recursive=recursive,kind='folder' if dirs else 'file' if files else 'launcher' if launchers else 'object')
        generation = e.access.generation
        if cancelled():
            raise InterruptedError
        task = getattr(e,'request_id','')
        verdict = e.access.decision('list','luna',root,task,consume=True)
        allowed = e.access.allows(root,action)
        if verdict is False or (e.access.preset in ('read','deny') and not (allowed or verdict)):
            raise ValueError('Нет разрешения на список файлов в этой папке.')
        with directory_root(root) as base:
            self.once = None if allowed else generation
            if self.once is not None and not verdict and not e.approve(
                    'Список рабочего стола',str(root.joinpath(*names)),
                    'Имена, размеры и даты без чтения содержимого.'+(' Включая подпапки.' if recursive else '')):
                raise ValueError('Нет разрешения на список файлов.')
            if cancelled():
                raise InterruptedError
            if generation!=e.access.generation:
                raise ValueError('Доступ изменился. Запроси список заново.')
            with directory_root(root) as current:
                if not os.path.samestat(os.fstat(base),os.fstat(current)):
                    raise ValueError('Папка изменилась.')
            rows, remaining, skipped = [], 5000, False
            trace['reason'] = ''
            def incomplete(reason):
                nonlocal skipped
                skipped = True
                trace['reason'] = trace['reason'] or reason

            def check():
                if cancelled():
                    trace['reason'] = 'cancelled'
                    raise InterruptedError
                if generation != e.access.generation:
                    trace['reason'] = 'access'
                    raise ValueError('Доступ изменился. Запроси список заново.')

            def version(fd):
                s = os.fstat(fd)
                return s.st_dev,s.st_ino,s.st_ctime_ns,s.st_mtime_ns

            def candidates(fd):
                # Cache only names and traversal positions. Every returned file is
                # re-statted without following links, including on identical searches.
                key = version(fd),needle,recursive
                if key in self.names:
                    self.names.move_to_end(key)
                    cached,excluded = self.names[key]
                    trace['unsafe'] += excluded
                    yield from cached
                    return
                prior = trace['unsafe']
                found = []
                pos = 0
                budget = remaining
                with os.scandir(fd) as entries:
                    for pos,item in enumerate(entries,1):
                        check()
                        if pos>budget:
                            break
                        name = item.name
                        try:
                            if needle not in name.casefold() and not (recursive and item.is_dir(follow_symlinks=False)):
                                continue
                            components(name)
                        except ValueError:
                            trace['unsafe'] += 1
                            continue
                        found.append((pos,name))
                    found.append((pos,None))
                if pos<=budget and key[0]==version(fd) and len(needle)<=256:
                    self.names[key] = tuple(found),trace['unsafe']-prior
                    while len(self.names)>32 or sum(len(items) for items,_ in self.names.values())>6000:
                        self.names.popitem(last=False)
                yield from found

            def walk(fd, prefix, depth):
                nonlocal remaining, skipped
                before = version(fd)
                last = 0
                for pos,name in candidates(fd):
                    check()
                    remaining -= pos-last
                    last = pos
                    if remaining<0:
                        incomplete('limit')
                        return
                    if name is None:
                        break
                    try:
                        info = os.stat(name,dir_fd=fd,follow_symlinks=False)
                        is_dir = stat.S_ISDIR(info.st_mode)
                        if is_dir and recursive and depth>=8:
                            incomplete('depth')
                        if is_dir and recursive and depth<8:
                            with directory(fd,[name]) as child:
                                walk(child,prefix+name+'/',depth+1)
                        if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1):
                            if stat.S_ISLNK(info.st_mode):
                                totals['link'] += 1  # No name, target, or followable receipt.
                            trace['unsafe'] += 1
                            continue
                        kind = 'folder' if is_dir else 'launcher' if name.casefold().endswith('.desktop') else 'file'
                        totals[kind] += 1
                        if trace['kind'] not in ('object',kind) or needle not in name.casefold():
                            continue
                        if folder and q.startswith('есть ли') and needle!=name.casefold():
                            continue
                        if ext and Path(name).suffix.casefold()!='.'+ext:
                            continue
                        suffix = '' if overview or not detail else metadata(name,is_dir,info.st_size,info.st_mtime_ns)
                        rows.append((prefix+name,is_dir,stamp(info),suffix))
                    except PermissionError:
                        incomplete('access')
                    except FileNotFoundError:
                        incomplete('changed')
                    except OSError:
                        incomplete('read')
                if before != version(fd):
                    incomplete('changed')
            with directory(base,names) as fd:
                try:
                    walk(fd,'',0)
                except PermissionError:
                    incomplete('access')
                except OSError:
                    incomplete('read')
                check()
                if self.once is None and not e.access.allows(root,action):
                    incomplete('access')
                with directory_root(root) as current:
                    if not os.path.samestat(os.fstat(base),os.fstat(current)):
                        incomplete('changed')
        seen = min(5000,5000-remaining)
        trace.update(totals=totals,seen=seen,accepted=len(rows),filtered=max(0,seen-len(rows)-trace['unsafe']),complete=not skipped)
        if not skipped and not (names or recursive or search or ext or overview):
            trace['root_counts'] = tuple(totals[k] for k in ('file','folder','launcher','link'))
        if skipped:
            e.access.record('Список рабочего стола',str(root),'Неполный обход')
            reason = dict(limit='достигнут предел 5000 записей',depth='превышена глубина 8',
                          read='ошибка чтения',access='нет доступа',changed='каталог изменился')
            return 'Обход неполный — '+reason[trace['reason']]+'. Уточни папку или повтори запрос.'
        e.access.record('Список рабочего стола',str(root),'Выполнено')
        from .selection import position
        rows.sort(key=lambda row:natural_key(row[0]))
        if objects:
            return tuple((name,folder) for name,folder,_,_ in rows)
        if overview and not re.search(r'какие файлы|какие папки|список|перечисли|подробн|все файлы',q):
            folders = sum(bool(row[1]) for row in rows)
            result = f'На рабочем столе файлов — {len(rows)-folders}, папок — {folders}.'
            if len(rows)==1:
                result += ' '+rows[0][0]
            return result
        if not overview and re.search(r'\b(?:сколько|количество)\b',q):
            if files:
                self.selection = tuple(Receipt(root,'/'.join(names+[name]),rev) for name,_,rev,_ in rows)
            else:
                self.labels = tuple(name+('/' if folder else '') for name,folder,_,_ in rows)
            if not names and not recursive and not search and trace['kind']=='object' and 'объект' in q:
                n=len(rows)+totals['link']
                trace['aggregate_total']=n
                if 'только число' in q:
                    return str(n)
                return (f"Всего объектов на столе без скрытых — {n}. "
                        f"Файлов — {totals['file']}, папок — {totals['folder']}, "
                        f"ярлыков — {totals['launcher']}, символических ссылок — {totals['link']}.")
            return str(len(rows))
        if 'измен' in q and 'последн' in q or recent_request(question):
            trace['order'] = 'mtime'
            rows.sort(key=lambda row:-row[2][3])
            requested = position(q)
            if requested and requested.start is not None and requested.start < 0:
                pick = slice(0,-requested.start)
            else:
                pick = requested or slice(0,1)
        else:
            pick = position(q) if not overview and not search else None
        self.pick = pick
        trace['position'] = (pick.start,pick.stop) if pick else None
        compact = not (overview or detail or search or re.search(r'\b(?:все|весь|полный|перечисли|список|только)\b',q))
        full = re.search(r'\b(?:все (?:файлы|папки)|видишь|видите|можешь увидеть)\b',q)
        limit = 5000 if full or spec.numbered or ext and re.search(r'\b(?:только|все)\b',q) else 5 if compact and len(rows)>12 else 100
        shown = rows[pick] if pick else rows[:limit]
        if files and not overview:
            # Only files can carry a receipt. Folders and launchers are labels.
            self.selection = tuple(Receipt(root,'/'.join(names+[name]),rev) for name,_,rev,_ in rows)
            self.shown = self.selection[pick] if pick else self.selection[:limit]
        elif not overview:
            self.labels = tuple(name+('/' if folder else '') for name,folder,_,_ in rows)
            self.displayed = self.labels[pick] if pick else self.labels[:limit]
        trace.update(displayed=len(shown),limit=limit)
        if pick and not shown:
            return f'Такого номера нет. Всего в списке — {len(rows)}.'
        labels = [name+('/' if folder else '')+suffix for name,folder,_,suffix in shown]
        summary = ''
        if (files and not names and not recursive and not search and not ext and
                (totals['folder'] or totals['launcher'] or totals['link'])):
            summary = f"Отдельно на столе папок — {totals['folder']}, ярлыков — {totals['launcher']}"
            if totals['link']:
                summary += f", символических ссылок — {totals['link']}"
            summary += '.\n'
        if spec.numbered and labels:
            ordered = '\n'.join(f'{i}. {label}' for i,label in enumerate(labels,1))
            if 'нумерованн' in q or 'только' in q:
                return ordered
            kind={'file':'Файлов','folder':'Папок','launcher':'Ярлыков','object':'Объектов'}[trace['kind']]
            order='по дате изменения' if trace['order']=='mtime' else 'по имени'
            return f'{kind} — {len(rows)}. Порядок {order}.\n'+summary+ordered
        if overview or detail:
            title = 'Файловая система · '+str(root.joinpath(*names))+'\n'
        elif dirs and 'проект' in q:
            title = 'Папки (возможные проекты)\n'
        else:
            title = ''
        if not pick and len(shown)<len(rows):
            trace['preview'] = True
            preview = '\n'.join(f'{i}. {label}' for i,label in enumerate(labels,1))
            order = 'по дате изменения' if trace['order']=='mtime' else 'по имени'
            return (title+f'Показаны {len(shown)} из {len(rows)} {order}.\n'+summary+preview+
                    '\nЧтобы раскрыть список, скажи «Покажи все».')
        if not title and not pick and files and 1<=len(labels)<=12 and 'только' not in q and not full:
            n = len(labels)
            if recursive or names:
                title = 'Найдено'
            else:
                title = 'На рабочем столе'
            unit = 'файл' if n==1 else 'файла' if n<=4 else 'файлов'
            names_text = ', '.join(labels[:-1])+' и '+labels[-1] if n>1 else labels[0]
            result = f'{title} {n} {unit} — '+names_text
            if compact and n>1:
                result += ' (по имени)'
            if term and n>1:
                result += '\nКакой файл нужен?'
            return result
        result = title+('\n'.join(labels) or 'Совпадений нет.')
        return result


ARCHIVES=('.zip','.rar','.7z','.tar','.tgz','.tar.gz','.tar.xz','.tar.bz2',
          '.tbz2','.txz','.gz','.bz2','.xz','.zst','.tar.zst')


def grouped(engine,key,text,cancelled):
    """Keep immutable top-level names, never infer an openable selection."""
    from .task_state import directory_revision
    from .desk_query import parse
    q=' '.join(text.lower().replace('ё','е').split()).strip(' !?.')
    initial=(re.search(r'на (?:моем )?рабочем столе',q) and re.search(r'\bпап(?:ки|ок)\b',q)
             and re.search(r'\bфайл(?:ы|ов)\b',q) and not re.search(r'ярлык|подпап|в папке|сколько|только|кроме|без |по имени|сначала',q)
             and re.match(r'(?:покажи|расскажи|перечисли|назови|что|какие)\b',q)
             and not re.search(r'открой|запусти|создай|удали|окна|приложени',q)
             and not any((parse(q).visual,parse(q).extension,parse(q).deep)))
    from .selection import archive_count, continuation
    archives=archive_count(q)
    expand=continuation(q) or q=='покажи все'
    previous=engine.groups.pop(key,None)
    if archives and not previous and engine.selections.get(key):
        return
    if not initial and not archives and not (expand and previous):
        return
    if not engine.desktop or not engine.access:
        raise ValueError('Нужен доступ к списку рабочего стола.')
    revision=directory_revision(engine)
    if initial:
        engine.selections.pop(key,None)
        inv=engine.desktop.inventory
        rows=inv.list(text,cancelled,overview=True,objects=True)
        if isinstance(rows,str):
            engine.outcome='partial'
            return rows
        folders=tuple(n for n,d in rows if d)
        files=tuple(n for n,d in rows if not d and not n.lower().endswith('.desktop'))
        if revision is not None and revision!=directory_revision(engine):
            raise ValueError('Каталог изменился. Запроси список заново.')
        previous=(engine.access.generation,revision,folders,files,False)
    elif (not previous or previous[:2]!=(engine.access.generation,revision)
          or revision is None and engine.access.preset!='custom'):
        engine.outcome='waiting'
        return 'Нет актуального списка с тем же доступом. Показать папки и файлы заново?'
    if cancelled():
        raise InterruptedError
    _,_,folders,files,subset=previous
    archives=bool(archives or subset)
    engine.groups[key]=(*previous[:4],archives)
    if archives:
        names=tuple(n for n in files if n.casefold().endswith(ARCHIVES))
        groups=[('Архивы',names)]
    else:
        groups=[('Папки',folders),('Файлы',files)]
    limit=5000 if expand or revision is None else 7
    lines=[]
    for title,names in groups:
        lines.append(f'{title} ({len(names)})')
        lines.extend(names[:limit])
        if len(names)>limit:
            lines.append(f'Показано {limit} из {len(names)}.')
    if any(len(names)>limit for _,names in groups):
        lines.append('Чтобы раскрыть список, скажи «Покажи все».')
    return '\n'.join(lines)
