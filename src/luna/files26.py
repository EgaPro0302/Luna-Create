"""Scoped local search and previewed, no-replace batches for Engine.answer.

Results refer to observed inodes, never to the current directory ordering.
Only the chat holds these references and the last batch undo journal.
"""
from collections import Counter, deque
import ctypes
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import difflib
import fnmatch
from io import BytesIO
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED

from .file_tools import (components, directory, directory_root, natural_key, publish, Receipt,
                         regular, snapshot, stamp, validate_root, contains_text, TEXT)
from .selection import position, continuation, list_reference
from .documents import DOCUMENTS, IMAGES
from . import file_tools

_BATCH = Lock()
MIB = 1024**2
_SEARCH = re.compile(r'(?:найди|поищи|отыщи|ищи)(?: и (открой))? (?:мне )?(?:все )?'
                     r'(файлы?|документ(?:ы)?|папк[уи]|каталоги?) (.+)',re.I)
_SORT = re.compile(r'(?:рассортируй|разложи|отсортируй) файлы(?: в (?:этой|выбранной) папке)?'
                   r' по (?:типам|расширениям)(?: в (?:этой|выбранной) папке)?',re.I)
_ZIP = re.compile(r'(?:распакуй|разархивируй|извлеки)(?: архив)? (.+?\.zip)(?:[»"])?(?: в (?:папку )?(.+))?',re.I)
# Verb and reference are parsed separately. Only complete file references
# qualify; a numbered paragraph, browser tab or unrelated phrase is not a file.
_READ = ('прочти','прочитай','покажи текст','покажи содержимое',
         'что в','что во','что написано в','что написано во')
_VERB = '|'.join((*_READ,'открой','покажи','выбери','назови','как называется','где находится'))
_RANK = re.compile(
    rf'(?:(?:нет|а|теперь|и),? )*(?:({_VERB}) )?'
    r'(из )?(?:(?:файл|документ|результат) )?(?:(?:номер|под номером|№) ?)?'
    r'([а-яё]+|\d+(?:-?(?:й|ый|ой|ий|ом|го))?)'
    r'(?: (?:файл[ае]?|документ[ае]?|результат[ае]?|папки))?'
    r'(?: из (?:них|списка|(?:показанных|найденных|этих)(?: (?:файлов|документов|результатов))?|результатов(?: поиска)?))?'
    r'( с конца)?',re.I)
_SELECTED = re.compile(rf'({_VERB}) (?:его|ее|эту папку|нем|нем текст|выбранный(?: файл| документ)?|этот (?:файл|документ)|этом файле)',re.I)
_PAGE = 50
_MAX_RESULTS = 500


def clean(text):
    return text.strip().strip('«»"“”„')


def folded(text):
    return text.casefold().replace('ё','е')


def mounted(fd):
    """Distinguish bind mounts too. Never traverse a second mount accidentally."""
    for line in Path(f'/proc/self/fdinfo/{fd}').read_text().splitlines():
        if line.startswith('mnt_id:'):
            return int(line.split()[1])
    raise ValueError('Не удалось проверить точку монтирования.')


@dataclass(frozen=True)
class Query:
    name: str
    folder: bool = False
    content: bool = False
    local: bool = False
    open: bool = False
    sub: str = ''
    size: int = 0
    day: str = ''
    broad: bool = False
    method: str = 'name'
    multiple: bool = False
    suffixes: tuple = ()
    current: bool = False
    newest: bool = False


def syntax(text):
    """Mask quoted tokens without changing offsets into original paths and text."""
    return re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”|„[^“]*“',lambda m:'_'*len(m[0]),text)


# Treat the search method as a modifier, independent of the order of
# filters. Mask quoted names first, so a literal phrase cannot enable OCR
# or content access. Conflicting methods require a new choice.
_METHODS = {
    'name': ('по названию','по имени','с именем','под названием'),
    'text': ('со словом','с текстом','по содержимому','по содержанию','с фразой','по фразе'),
    'semantic': ('по смыслу',),
    'ocr': ('с надписью',),
}
_METHOD = re.compile(r'(?:^| )('+'|'.join(
    word for words in _METHODS.values() for word in words)+r')(?= |$)',re.I)


def search_method(body,previous=None):
    for _ in range(3):
        masked=syntax(body)
        m=next((m for m in _METHOD.finditer(masked)
                if m.start()==0 or m.end()==len(masked)),None)
        if not m:
            return body,previous
        method=next(key for key,words in _METHODS.items() if folded(m[1]) in words)
        if previous is not None and method!=previous:
            raise ValueError('Укажи один способ поиска или заключи буквальное название в кавычки.')
        previous=method
        body=(body[:m.start()]+body[m.end():]).strip()
    raise ValueError('Уточни способ поиска и заключи буквальное название в кавычки.')


def query(text):
    # Keep syntax separate from literals: a filename can itself contain a
    # date, a service name or an instruction.
    typed = re.fullmatch(
        r'((?:найди|поищи|отыщи|ищи)(?: и открой)? (?:мне )?(?:все )?)'
        r'(последний измен[её]нный |самый свежий )?'
        r'(текстовы[йе] (?:документ[ы]?|файлы?)|pdf|txt|docx|xlsx|изображения|вложенную папку)'
        r'(?: (.*))?',text,re.I)
    suffixes = ()
    newest = False
    if typed:
        from .pdf_search import REQUEST as page_request
        if page_request.fullmatch(text.strip(' !?.')):
            return
        verb,latest,kind,tail=typed.groups()
        newest=bool(latest)
        kind=folded(kind)
        if kind.startswith('вложенн'):
            noun='папку'
        else:
            noun='файлы'
            suffixes=(('.txt','.md','.log') if kind.startswith('текстовы') else
                      tuple(IMAGES) if kind=='изображения' else ('.'+kind,))
        text=verb+noun+' '+(tail or '*')
    text=re.sub(r'^((?:найди|поищи|отыщи|ищи) (?:все )?(?:файлы|документы)),? '
                r'(?:которые я (?:изменял[а]?|изменил[а]?|менял[а]?)|измен[её]нные) '
                r'(сегодня|вчера|позавчера)\b',r'\1 за \2',text,flags=re.I)
    m = _SEARCH.fullmatch(text)
    if not m:
        return
    verb,noun,body = m.groups()
    if folded(noun).startswith(('папк','каталог')):
        body=re.sub(r'^с проектом ','',body,flags=re.I)
    pattern = syntax(body)
    if re.search('[«»"“”„]',pattern):
        raise ValueError('Закрой кавычки вокруг имени или текста.')
    if re.search(r'\b(?:по страницам|на рабочем столе|по номеру)\b',pattern,re.I):
        return
    current = bool(re.search(r'\b(?:в этой папке|только в ней|только здесь)\b',pattern,re.I))
    local = current
    if m:=re.search(r'(?:^|,? )(?:(?:только здесь|(?:только )?в этой папке|только в ней|во всех папках|включая подпапки)(?:,? |$))+$',pattern,re.I):
        body = body[:m.start()]
    if m:=re.match(r'(?:только здесь|(?:только )?в этой папке|только в ней),? ',syntax(body),re.I):
        body = body[m.end():]
    sub = ''
    if m:=re.search(r'(?:^|,? )(?:только )?в папке (.+)$',syntax(body),re.I):
        sub = clean(body[m.start(1):])
        body,local = body[:m.start()],True
    body,method = search_method(body)
    if method=='text' and re.search(r' внутри$',syntax(body),re.I):
        body=body[:-7].strip()
    size,day = 0,''
    if m:=re.search(r'(?:^| )за (\d\d\.\d\d\.\d{4}|сегодня|вчера|позавчера)$',body,re.I):
        if m[1][0].isdigit():
            try:
                datetime.strptime(m[1],'%d.%m.%Y')
            except ValueError:
                raise ValueError('Укажи существующую дату в формате ДД.ММ.ГГГГ.') from None
            day = m[1]
        else:
            offset = ('сегодня','вчера','позавчера').index(folded(m[1]))
            day = (datetime.now()-timedelta(days=offset)).strftime('%d.%m.%Y')
        body = body[:m.start()]
    if m:=re.search(r'(?:^| )(больше|меньше) (\d{1,12}) ?(кб|мб|б)$',body,re.I):
        size = int(m[2])*{'б':1,'кб':1024,'мб':MIB}[folded(m[3])]
        if folded(m[1])=='меньше':
            size = -size
        body = body[:m.start()]
    body,method = search_method(body,method)
    method = method or 'name'
    name = clean(body) or '*'
    if method!='name' and not clean(body):
        raise ValueError('Укажи текст, который нужно найти.')
    if method=='name' and (ext:=re.fullmatch(r'(?:с расширением|формата|типа) \.?([a-z0-9]{1,12})',body,re.I)):
        name = '*.'+ext[1]
    return Query(name,folded(noun).startswith(('каталог','папк')),method!='name',local,bool(verb),
                 sub,size,day,method=method,multiple=folded(noun).endswith(('ы','и')),
                 suffixes=suffixes,current=current,newest=newest)


def score(spec,name,info):
    if spec.suffixes and Path(name).suffix.casefold() not in spec.suffixes:
        return 0
    if (spec.size>0 and info.st_size<=spec.size or spec.size<0 and info.st_size>=-spec.size
            or spec.day and datetime.fromtimestamp(info.st_mtime).strftime('%d.%m.%Y')!=spec.day):
        return 0
    if spec.content:
        return 1
    key,token = folded(name),folded(spec.name)
    if key==token:
        return 5
    if token in key or fnmatch.fnmatchcase(key,token):
        return 4
    if len(token)<4 or len(token)>180 or any(c in token for c in '*?['):
        return 0
    candidate = key if '.' in token else Path(key).stem
    if abs(len(candidate)-len(token))>max(2,len(token)//3):
        return 0
    return 2 if difflib.SequenceMatcher(None,candidate,token).ratio()>=(.61 if spec.broad else .78) else 0


class Operation:
    def __init__(self,engine,state,cancelled,progress):
        self.engine,self.state = engine,state
        self.cancelled,self.progress = cancelled,progress
        self.access = engine.access
        self.generation = self.access.generation
        self.task = state.get('task_id',getattr(engine,'request_id',''))
        self.root = Path(engine.tool_root)
        self.grants = {}
        self.key = (getattr(engine,'folder',None),state.get('chat_id'),engine.tool_root)
        self.vector = None

    def select(self,item):
        self.state['selected26'] = item
        if self.state['query26'].folder:
            self.state['folder26'] = item
        if item.root==self.root and not self.state['query26'].folder and hasattr(self.engine,'receipts'):
            self.engine.receipts[self.key] = item
            self.engine.last_files[self.key] = item.path

    def match_body(self,spec,fd,name,s,pending):
        suffix = Path(name).suffix.casefold()
        formats = IMAGES if spec.method=='ocr' else DOCUMENTS
        if suffix not in formats or s.st_size>20*MIB:
            pending['формат или размер']+=1
            return 0
        def stop():
            self.check()
            return False
        if spec.method=='text' and suffix in TEXT:
            try:
                return int(contains_text(fd,name,s,spec.name,stop))
            except UnicodeDecodeError:
                pass  # The local document reader also supports CP1251.
        raw = snapshot(fd,name,s)
        from .documents import parts
        # The reader receives a bounded private snapshot, never a mutable path.
        with TemporaryDirectory() as tmp:
            copy = Path(tmp)/('document'+suffix)
            copy.write_bytes(raw)
            chunks = []
            size = 0
            for _,body in parts(copy,stop):
                self.check()
                if spec.method!='semantic' and folded(spec.name) in folded(body):
                    return 1
                size += len(body)+1
                if size>2*MIB:
                    pending['лимит текста документа']+=1
                    break
                if spec.method=='semantic':
                    chunks.append(body)
            if not chunks:
                return 0
            body = '\n'.join(chunks)
        from .semantic import encode
        if self.vector is None:
            self.progress('','Загружаю локальный индекс для поиска по смыслу')
            self.vector = encode([spec.name],stop)[0]
        score = 0.
        for start in range(0,len(body),8*500):
            windows = [body[k:k+600] for k in range(start,min(len(body),start+8*500),500)]
            score = max(score,float(max(encode(windows,stop) @ self.vector)))
        return score if score>=.6 else 0

    def check(self):
        if self.cancelled():
            raise InterruptedError
        if self.access.generation!=self.generation or self.root!=Path(self.engine.tool_root or ''):
            raise PermissionError('Папка или права изменились. Повтори запрос.')

    def permit(self,root,group):
        self.check()
        identity = stamp(validate_root(root).stat())[:2]
        if (root,group) in self.grants:
            if (self.grants[root,group]!=identity or
                    self.access.decision(group,'luna',str(root),self.task) is False):
                raise PermissionError('Папка или права изменились. Повтори запрос.')
            return
        verdict = self.access.decision(group,'luna',str(root),self.task,consume=True)
        tool = {'list':'search_files','read':'read_file','write':'create_file'}[group]
        if verdict is False or verdict is None and not self.access.allows(root,tool):
            label = {'list':'список','read':'чтение','write':'запись'}[group]
            raise PermissionError(f'Нет разрешения на {label} в папке {root}. Проверь «Доступ».')
        self.grants[root,group]=identity

    def reply(self,status,message):
        self.check()
        self.engine.outcome = status
        return message

    def roots(self,spec):
        roots = [self.root]
        for rule in self.access.rules():
            if (rule['category']=='list' and rule['mode']=='allow'
                    and rule['app'] in ('*','luna') and rule['scope']!='*'):
                path = Path(rule['scope'])
                if path not in roots:
                    roots.append(path)
        if spec.local and not Path(spec.sub).is_absolute():
            roots = roots[:1]
        path = Path(spec.sub or spec.name)
        if path.is_absolute() and (spec.sub or not spec.content):
            for root in sorted(roots,key=lambda r:-len(r.parts)):
                if path.is_relative_to(root):
                    relative = str(path.relative_to(root))
                    if spec.sub:
                        return [root],replace(spec,sub='' if relative=='.' else relative)
                    return [root],replace(spec,name=relative)
            raise PermissionError('Указанный путь вне разрешённых папок.')
        return roots,spec

    def search(self,spec):
        if spec.current and (folder:=self.state.get('folder26')):
            self.verify_folder(folder)
            spec=replace(spec,sub=str(folder.trusted_path),current=False)
        elif spec.current and self.state.get('found26') and self.state['query26'].folder:
            return self.reply('waiting','Какую папку из показанного списка выбрать? Укажи номер.')
        if spec.folder:
            self.state.pop('folder26',None)
        self.state.pop('read26',None)
        for attr in ('receipts','last_files','selections'):
            getattr(self.engine,attr,{}).pop(self.key,None)
        self.state.pop('found26',None)
        self.state.pop('matches26',None)
        self.state.pop('selected26',None)
        self.state.pop('query26',None)
        original = spec
        if spec.folder and spec.content:
            raise ValueError('Укажи поиск по содержимому файлов.')
        roots,spec = self.roots(spec)
        pending = Counter()
        seen = set()
        found = []
        scanned = count = 0
        last = monotonic()
        prefix = components(spec.sub) if spec.sub else []
        if '/' in spec.name and not spec.content:
            exact = components(spec.name)
            prefix += exact[:-1]
            spec = replace(spec,name=exact[-1])
        scope = ', '.join(str(root.joinpath(*prefix)) for root in roots)
        self.progress('','Ищу в разрешённых папках')
        for root in roots:
            try:
                self.check()
                root = validate_root(root)
                self.permit(root,'list')
                if spec.content:
                    self.permit(root,'read')
                with directory_root(root) as base:
                    mount = mounted(base)
                    queue = deque([prefix])
                    if not spec.content:
                        # Try the exact path and recent folders before breadth-first discovery.
                        recent = self.state.get('recent26',())
                        for item in recent:
                            if item.root==root:
                                parent = components(item.path)[:-1]
                                if parent[:len(prefix)]==prefix and parent!=prefix:
                                    queue.append(parent)
                        if not any(c in spec.name for c in '*?['):
                            components(spec.name)
                            try:
                                with directory(base,prefix) as fd:
                                    if mounted(fd)==mount:
                                        hit = os.stat(spec.name,dir_fd=fd,follow_symlinks=False)
                                        if stat.S_ISREG(hit.st_mode) and hit.st_nlink==1:
                                            self.progress('','Проверяю точное имя и возможные дубликаты')
                            except InterruptedError:
                                raise
                            except OSError:
                                pass
                    while queue:
                        self.check()
                        parts = queue.popleft()
                        try:
                            with directory(base,parts) as fd:
                                info = os.fstat(fd)
                                key = (info.st_dev,info.st_ino)
                                if key in seen:
                                    continue
                                if mounted(fd)!=mount:
                                    pending['вложенные диски']+=1
                                    continue
                                seen.add(key)
                                with os.scandir(fd) as entries:
                                    for entry in entries:
                                        self.check()
                                        scanned += 1
                                        if scanned%64==0 and monotonic()-last>.15:
                                            last = monotonic()
                                            self.progress('',f'Проверено {scanned} · совпадений {count}')
                                        name = entry.name
                                        try:
                                            components(name)
                                            if len(parts)>=24:
                                                pending['слишком глубокие']+=1
                                                continue
                                            s = entry.stat(follow_symlinks=False)
                                            folder = stat.S_ISDIR(s.st_mode)
                                            if folder:
                                                queue.append(parts+[name])
                                            elif not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:
                                                pending['ссылки и специальные']+=1
                                                continue
                                            if folder!=spec.folder:
                                                continue
                                            rank = score(spec,name,s)
                                            if not rank:
                                                continue
                                            if spec.content:
                                                try:
                                                    rank = self.match_body(spec,fd,name,s,pending)
                                                except (ImportError,RuntimeError,ValueError):
                                                    pending['формат или распознавание']+=1
                                                    continue
                                                if not rank:
                                                    continue
                                            item = Receipt(root,'/'.join(parts+[name]),stamp(s))
                                            count += 1
                                            found.append((-s.st_mtime_ns if spec.newest else -rank,
                                                          natural_key(item.path),item))
                                            if len(found)>2*_MAX_RESULTS:
                                                found.sort(key=lambda t:t[:2])
                                                del found[_MAX_RESULTS:]
                                        except InterruptedError:
                                            raise
                                        except (OSError,ValueError):
                                            pending['скрытые или недоступные']+=1
                        except InterruptedError:
                            raise
                        except PermissionError:
                            pending['каталоги без доступа']+=1
                        except OSError:
                            pending['недоступные каталоги']+=1
                    with directory_root(root) as current:
                        if not os.path.samestat(os.fstat(base),os.fstat(current)):
                            raise ValueError('Во время поиска папка изменилась.')
            except InterruptedError:
                raise
            except FileNotFoundError:
                pending['папка отсутствует или диск отключён']+=1
            except PermissionError:
                pending['нет разрешения']+=1
            except OSError:
                pending['ошибка диска']+=1
        self.check()
        self.progress('',f'Проверено {scanned} · совпадений {count}')
        found.sort(key=lambda t:t[:2])
        if spec.newest and found:
            found = [row for row in found if row[0]==found[0][0]]
            count=len(found)
        self.state['matches26'] = [item for _,_,item in found[:_MAX_RESULTS]]
        rows = self.state['matches26'][:_PAGE]
        limits = ('\nПропущено · '+', '.join(f'{why} ({n})' for why,n in pending.items())) if pending else ''
        self.state['query26'] = original
        if rows:
            self.state['recent26'] = rows[:10]
        if spec.method=='semantic' and rows:
            limits += '\nВозможные совпадения по смыслу. Проверь выбранный текст.'
        self.state['found26'] = rows
        self.state['summary26'] = count,limits
        if not rows:
            if pending:
                status = 'forbidden' if 'нет разрешения' in pending else 'partial'
                return self.reply(status,f'Поиск неполный · {scope}.'+limits)
            if spec.broad:
                return self.reply('not_found',f'Проверила {scope}, включая вложенные папки и варианты имени. Совпадений нет.')
            # Keep the short legacy desktop answer. The progress event names its scope.
            if getattr(getattr(getattr(self.engine,'desktop',None),'inventory',None),'root',None)==self.root and len(roots)==1 and not prefix:
                self.progress('','Проверено · '+scope)
                return self.reply('not_found','Совпадений нет.')
            return self.reply('waiting',f'В {scope} совпадений нет. Помнишь часть названия или расширение?')
        if len(rows)==1:
            self.select(rows[0])
        if (len(rows)==1 and (spec.open or not spec.multiple and not spec.broad) and -found[0][0]==5 and not pending and not spec.folder
                and Path(rows[0].path).suffix.casefold() in DOCUMENTS+IMAGES):
            if spec.open or self.access.allows(rows[0].root,'read_file'):
                return self.open(rows[0],False)
        return self.show(count,limits)

    def verify_folder(self,item):
        """A bound folder may gain children, but cannot change identity."""
        self.permit(item.root,'list')
        with directory_root(validate_root(item.root)) as base, directory(base,components(item.path)) as fd:
            info=os.fstat(fd)
            if stamp(info)[:2]!=item.revision[:2] or mounted(fd)!=mounted(base):
                raise ValueError('Выбранная папка изменилась. Выбери её заново.')
            return replace(item,revision=stamp(info))

    def verify(self,item):
        self.permit(item.root,'list')
        names = components(item.path)
        with directory_root(validate_root(item.root)) as base, directory(base,names[:-1]) as fd:
            s = os.stat(names[-1],dir_fd=fd,follow_symlinks=False)
            if mounted(fd)!=mounted(base) or stamp(s)!=item.revision or stat.S_ISLNK(s.st_mode):
                raise ValueError('Выбранный объект изменился. Повтори поиск.')
            return s

    def show(self,count,limits='',start=0,rows=None):
        rows = self.state['found26'] if rows is None else rows
        lines = []
        for i,item in enumerate(rows[start:],start+1):
            s = self.verify(item)
            date = datetime.fromtimestamp(s.st_mtime).strftime('%d.%m.%Y %H:%M')
            lines.append(f'{i}. {item.trusted_path} · {date} · {s.st_size} Б')
        more = f' из {count}' if count>len(rows) else ''
        title = f'Показано {len(rows)}{more}.'
        spec = self.state['query26']
        choose = len(rows)>1 and (spec.open or not spec.multiple)
        if choose:
            title += ' Какой файл выбрать?' if not spec.folder else ' Какую папку выбрать?'
        if count>len(rows):
            title += ' Скажи «Покажи ещё».' if len(rows)<_MAX_RESULTS else ' Уточни условие поиска.'
        result = self.reply('partial' if limits or count>len(rows) else 'waiting' if choose else 'ok',
                            title+'\n'+'\n'.join(lines)+limits)
        self.state['found26'] = rows
        return result

    def read(self,item):
        """Read a fresh, authorized receipt without changing the configured root."""
        self.permit(item.root,'read')
        def check():
            self.check()
            current = self.verify(item)
            if not stat.S_ISREG(current.st_mode) or current.st_mode&0o111:
                raise ValueError('Для чтения выбери обычный документ.')
            return True
        check()
        self.progress('','Проверяю выбранный документ')
        status = 'Не завершено'
        try:
            text = file_tools.execute(item.root,'read_file',item.path,'',lambda *_:check(),
                                      self.cancelled,revision=item.revision,recheck=check)
            check()
            if len(text)>3000:
                text = text[:3000]+'\n[Показано начало документа]'
            status = 'Выполнено'
            self.select(item)
            prior=self.state.get('read26',())
            self.state['read26']=[r for r in prior if r!=item][-1:]+[item]
            return self.reply('partial' if '[Показано начало документа]' in text else 'ok',
                              text if text.strip() else 'Файл пуст.')
        finally:
            self.access.record('Чтение файла',item.path,status)

    def act(self,item,verb):
        self.verify(item)
        if verb in _READ:
            return self.read(item)
        self.select(item)
        if verb=='открой':
            return self.open(item,False)
        if verb=='где находится':
            return self.reply('ok',str(item.trusted_path))
        return self.reply('ok',item.path)

    def open(self,item,adjacent):
        from PySide6.QtCore import QProcess
        self.permit(item.root,'read')
        s = self.verify(item)
        folder = stat.S_ISDIR(s.st_mode)
        if folder:
            with directory_root(item.root) as base, directory(base,components(item.path)) as fd:
                if mounted(fd)!=mounted(base) or stamp(os.fstat(fd))!=item.revision:
                    return self.reply('forbidden','Папка находится на другом диске или изменилась.')
        elif not stat.S_ISREG(s.st_mode) or s.st_mode&0o111 or Path(item.path).suffix.casefold() not in DOCUMENTS+IMAGES:
            return self.reply('forbidden','Открываю только поддерживаемые документы и изображения без права запуска.')
        app = 'dolphin' if adjacent or folder else '*'
        if self.access.decision('control',app,task=self.task) is False:
            return self.reply('forbidden','Открытие запрещено настройками управления.')
        if not self.engine.approve or not self.engine.approve(
                'Показать в Dolphin' if app=='dolphin' else 'Открытие файла',str(item.trusted_path),
                'Показать рядом в файловом менеджере.' if adjacent else
                'Открыть папку.' if folder else 'Передать приложению по умолчанию.'):
            return self.reply('waiting',f'Нашла {item.trusted_path}. Открытие не разрешено.')
        self.verify(item)
        if self.access.decision('control',app,task=self.task,consume=True) is False:
            return self.reply('forbidden','Управление запрещено. Открытие отменено.')
        self.check()
        program = '/usr/bin/dolphin' if app=='dolphin' else '/usr/bin/xdg-open'
        args = ['--select'] if adjacent else []
        self.engine.effect_requested = True
        sent,_ = QProcess.startDetached(program,args+[str(item.trusted_path)])
        if not sent:
            return self.reply('unavailable','Не удалось передать запрос приложению.')
        label = 'Запрос на выделение в Dolphin' if adjacent else 'Запрос на открытие'
        return self.reply('sent',f'{label} передан · {item.path}. Окно не проверено.')

    def follow(self,q):
        q = list_reference(q)
        rows = self.state.get('found26')
        if rows is None:
            return
        spec = self.state['query26']
        if re.fullmatch(r'(?:ищи|поищи|посмотри) (?:получше|по?глубже|глубже|тщательнее)(?:, (?:она?|он[ои]) точно (?:где-то |там )?есть)?',q):
            return self.search(replace(spec,broad=True,open=False))
        if q in ('не помню','не знаю','ищи дальше','продолжи поиск') and not rows:
            return self.search(replace(spec,broad=True,open=False))
        if not rows:
            return
        if q in ('покажи найденные','покажи результаты','покажи найденное','покажи результаты поиска'):
            return self.show(*self.state['summary26'])
        count,limits = self.state['summary26']
        if q in ('сколько найдено','сколько совпадений','сколько их','сколько всего','сколько результатов'):
            for root in {item.root for item in self.state['matches26']}:
                self.permit(root,'list')
            return self.reply('partial' if limits else 'ok',str(count)+limits)
        if q in ('не знаю','не помню'):
            return self.reply('partial' if limits else 'ok',
                              'Оставила найденные варианты. Выбери номер, когда будет удобно.'+limits)
        if mode:=continuation(q):
            matches = self.state['matches26']
            start = 0 if mode=='all' else len(rows)
            end = min(len(matches),start+_PAGE) if mode=='next' else len(matches)
            if end<=start:
                if count>len(matches):
                    return self.reply('partial',f'Показаны первые {len(matches)} из {count}. Уточни поиск.')
                return self.reply('partial' if limits else 'ok',f'Список показан полностью. Совпадений — {count}.'+limits)
            return self.show(count,limits,start,matches[:end])
        if re.fullmatch(r'(?:покажи|назови) (?:первые|последние) (?:[а-я]+|\d+)',q):
            if pick:=position(q):
                for item in rows[pick]:
                    self.verify(item)
                return self.reply('ok','\n'.join(item.path for item in rows[pick]))
        selected = _SELECTED.fullmatch(q)
        if selected or q in ('открой рядом','открой в папке','покажи в папке'):
            if q.endswith((' ее',' эту папку')) and not spec.folder:
                return
            item = self.state.get('selected26')
            if not item:
                return self.reply('waiting','Какой номер из показанных выбрать?')
            return self.act(item,selected[1]) if selected else self.open(item,True)
        if not (m:=_RANK.fullmatch(q)) or not (pick:=position(m[3]+(m[4] or ''))):
            return
        if m[2]:
            folders = list(dict.fromkeys(item.trusted_path.parent for item in rows))[pick]
            chosen = [item for item in rows if item.trusted_path.parent in folders]
        else:
            chosen = rows[pick]
        if not chosen:
            return self.reply('waiting','Такого номера в показанном списке нет.')
        for item in chosen:
            self.verify(item)
        if len(chosen)>1:
            answer = self.show(len(chosen),rows=chosen)
            self.state['matches26'] = chosen
            self.state['summary26'] = len(chosen),''
            self.state.pop('selected26',None)
            return answer
        verb=m[1]
        if not verb and self.state.get('read26') and re.match(r'^(?:а |и )?теперь ',q):
            verb='прочитай'
        return self.act(chosen[0],verb)

    def batch(self,archive=None,target=None,undo=False):
        root = validate_root(self.root)
        self.permit(root,'list')
        self.permit(root,'write')
        if archive:
            self.permit(root,'read')
        if not _BATCH.acquire(blocking=False):
            return self.reply('waiting','Другая операция с файлами ещё выполняется.')
        try:
            with directory_root(root) as base:
                return Batch(self,base).apply(archive,target,undo)
        finally:
            _BATCH.release()


@dataclass(frozen=True)
class Change:
    path: str
    revision: tuple
    origin: str = ''
    folder: bool = False


def split(path):
    parts = components(path)
    return parts[:-1],parts[-1]


def move(source,old,dest,new,revision,guard):
    rename = ctypes.CDLL(None,use_errno=True).renameat2
    before = regular(source,old)
    if stamp(before)!=revision:
        raise ValueError('Исходный файл изменился.')
    guard()
    if rename(source,os.fsencode(old),dest,os.fsencode(new),1):
        err = ctypes.get_errno()
        raise OSError(err,os.strerror(err))
    after = regular(dest,new)
    if stamp(after)[:4]!=revision[:4]:
        raise ValueError('Перемещение не удалось проверить.')
    return stamp(after)


class Batch:
    """Preview and execute the exact mapping under live directory descriptors."""
    def __init__(self,op,base):
        self.op,self.base = op,base
        self.mount = mounted(base)
        self.folders = {}
        self.changes = []
        self.moves = []
        self.reserved = set()
        self.archive = None

    def guard(self):
        self.op.check()
        for area,group in self.op.grants:
            self.op.permit(area,group)
        with directory_root(self.op.root) as current:
            if not os.path.samestat(os.fstat(self.base),os.fstat(current)):
                raise ValueError('Папка изменилась.')

    def validate(self,fd):
        if mounted(fd)!=self.mount:
            raise ValueError('Обнаружена вложенная точка монтирования.')

    def plan_folders(self,parent):
        for i in range(len(parent)):
            sub = '/'.join(parent[:i+1])
            if sub in self.reserved:
                raise ValueError('Имя каталога совпадает с файлом.')
            if sub not in self.folders:
                try:
                    with directory(self.base,parent[:i+1]) as fd:
                        self.validate(fd)
                        self.folders[sub] = stamp(os.fstat(fd))[:2]
                except FileNotFoundError:
                    self.folders[sub] = None

    def destination(self,proposed):
        parent,name = split(proposed)
        occupied = set()
        self.plan_folders(parent)
        if not parent or self.folders['/'.join(parent)]:
            with directory(self.base,parent) as fd:
                self.validate(fd)
                occupied = set(os.listdir(fd))
        file = Path(name)
        for i in range(1001):
            candidate = name if not i else f'{file.stem} ({i}){file.suffix}'
            path = '/'.join(parent+[candidate])
            if candidate not in occupied and path not in self.reserved and path not in self.folders:
                if len(os.fsencode(candidate))>255:
                    raise ValueError('Слишком длинное имя после разрешения коллизии.')
                self.reserved.add(path)
                return path
        raise ValueError('Слишком много одноимённых файлов.')

    def plan_zip(self,archive,target):
        source,name = split(archive)
        with directory(self.base,source) as fd:
            self.validate(fd)
            info = regular(fd,name)
            self.archive = Change(archive,stamp(info))
            raw = snapshot(fd,name,info)
        target = target or Path(name).stem
        components(target)
        data = {}
        with ZipFile(BytesIO(raw)) as z:
            if len(z.infolist())>256:
                raise ValueError('ZIP превышает лимит в 256 записей.')
            total = 0
            for member in z.infolist():
                self.guard()
                path = member.filename.removesuffix('/')
                components(path)
                mode = member.external_attr>>16
                if (member.flag_bits&1 or member.compress_type not in (ZIP_STORED,ZIP_DEFLATED)
                        or stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR)
                        or member.orig_filename!=member.filename or ':' in path):
                    raise ValueError('В ZIP есть ссылка, специальная или неподдерживаемая запись.')
                if member.is_dir():
                    if member.file_size or stat.S_ISREG(mode):
                        raise ValueError('Некорректная запись каталога в архиве.')
                    self.plan_folders(components(target+'/'+path))
                    continue
                if stat.S_ISDIR(mode):
                    raise ValueError('Каталог без завершающего разделителя в архиве.')
                total += member.file_size
                if member.file_size>20*MIB or total>64*MIB:
                    raise ValueError('Лимит распаковки 64 МиБ, один файл до 20 МиБ.')
                dest = self.destination(target+'/'+path)
                data[dest] = z.read(member)
                if len(data[dest])!=member.file_size:
                    raise ValueError('Размер записи ZIP изменился.')
                self.moves.append((path,dest,None))
        return data

    def plan_sort(self):
        with os.scandir(self.base) as items:
            for item in items:
                self.op.check()
                if not item.is_file(follow_symlinks=False) or item.name.startswith('.'):
                    continue
                components(item.name)
                info = regular(self.base,item.name)
                ext = Path(item.name).suffix[1:].casefold() or 'Без расширения'
                dest = self.destination(ext+'/'+item.name)
                self.moves.append((item.name,dest,stamp(info)))
                if len(self.moves)>256:
                    raise ValueError('Для сортировки выбери папку с числом файлов до 256.')

    def confirm(self,title,preview):
        self.guard()
        if not self.op.engine.approve or not self.op.engine.approve(title,str(self.op.root),preview):
            raise PermissionError('Операция отменена. Нет подтверждения.')
        self.guard()

    def extraction_guard(self):
        self.guard()
        if self.archive:
            source,name = split(self.archive.path)
            with directory(self.base,source) as fd:
                self.validate(fd)
                if stamp(regular(fd,name))!=self.archive.revision:
                    raise ValueError('Архив изменился после просмотра.')

    def create_folders(self):
        for path,prior in self.folders.items():
            parent,name = split(path)
            with directory(self.base,parent) as fd:
                self.validate(fd)
                if parent and stamp(os.fstat(fd))[:2]!=self.folders['/'.join(parent)]:
                    raise ValueError('Родительская папка изменилась.')
                if not prior:
                    self.extraction_guard()
                    os.mkdir(name,0o700,dir_fd=fd)
                with directory(fd,[name]) as child:
                    self.validate(child)
                    identity = stamp(os.fstat(child))[:2]
                    if not prior:
                        self.folders[path] = identity
                        self.changes.append(Change(path,identity,folder=True))
                    elif identity!=prior:
                        raise ValueError('Папка назначения изменилась.')

    def apply(self,archive,target,undo):
        if undo:
            return self.rollback()
        if archive:
            data = self.plan_zip(archive,target)
            title = 'Распаковка'
        else:
            self.plan_sort()
            title = 'Сортировка'
            data = {}
        new_folders=[name for name,identity in self.folders.items() if not identity]
        if not self.moves and not new_folders:
            return self.op.reply('not_found','Нет обычных файлов для операции.')
        prefix = (archive+'\n') if archive else ''
        preview = prefix+f'Без замены файлов · {len(self.moves)}\n'+'\n'.join(
            f'{source} → {dest}' for source,dest,_ in self.moves)
        if new_folders:
            preview+='\nНовые папки\n'+'\n'.join(new_folders)
        self.confirm(title,preview)
        fs = os.fstatvfs(self.base)
        if fs.f_bavail*fs.f_frsize < sum(map(len,data.values()))+(len(data)+len(self.folders))*fs.f_frsize:
            raise ValueError('Недостаточно свободного места для операции.')
        for name,_,revision in self.moves:
            if revision and stamp(regular(self.base,name))!=revision:
                raise ValueError('Состав файлов изменился после просмотра.')
        self.extraction_guard()
        self.op.engine.effect_requested = True
        previous = self.op.state.get('undo26')
        self.op.state['undo26'] = (self.op.root,stamp(os.fstat(self.base))[:2],self.changes)
        try:
            self.create_folders()
            for i,(name,dest,revision) in enumerate(self.moves):
                self.op.progress('',f'{title} · проверено {i} из {len(self.moves)}')
                parent,new = split(dest)
                with directory(self.base,parent) as fd:
                    self.validate(fd)
                    if stamp(os.fstat(fd))[:2]!=self.folders['/'.join(parent)]:
                        raise ValueError('Папка назначения изменилась.')
                    if archive:
                        publish(fd,new,data[dest],None,self.extraction_guard)
                        info = regular(fd,new)
                        if snapshot(fd,new,info)!=data[dest]:
                            raise ValueError('Распакованный файл не удалось проверить.')
                        self.changes.append(Change(dest,stamp(info)))
                    else:
                        actual = move(self.base,name,fd,new,revision,self.guard)
                        self.changes.append(Change(dest,actual,name))
        finally:
            if not self.changes and previous:
                self.op.state['undo26'] = previous
        self.guard()
        self.op.access.record(title,'','Выполнено')
        return self.op.reply('ok',f'{title} · проверено файлов {len(self.moves)}, новых папок {len(new_folders)}. '
                             'Для отката скажи «Отмени изменения».')

    def rollback(self):
        entry = self.op.state.get('undo26')
        if not entry or not entry[2]:
            return self.op.reply('unavailable','Нет обратимых операций в этом чате.')
        root,identity,changes = entry
        if root!=self.op.root or stamp(os.fstat(self.base))[:2]!=identity:
            raise ValueError('Для отката нужна исходная папка.')
        self.confirm('Откат изменений','\n'.join(
            f'{c.path} → {c.origin}' if c.origin else
            ('Убрать пустую папку ' if c.folder else 'Удалить созданный файл ')+c.path
            for c in reversed(changes)))
        self.op.engine.effect_requested = True
        for change in reversed(changes.copy()):
            self.guard()
            parent,name = split(change.path)
            try:
                with directory(self.base,parent) as fd:
                    self.validate(fd)
                    self.guard()
                    if change.folder:
                        with directory(fd,[name]) as child:
                            if stamp(os.fstat(child))[:2]!=change.revision:
                                continue
                        self.guard()
                        os.rmdir(name,dir_fd=fd)
                    elif change.origin:
                        move(fd,name,self.base,change.origin,change.revision,self.guard)
                    else:
                        self.guard()
                        if stamp(regular(fd,name))!=change.revision:
                            continue
                        os.unlink(name,dir_fd=fd)
                    try:
                        os.stat(name,dir_fd=fd,follow_symlinks=False)
                    except FileNotFoundError:
                        changes.remove(change)
            except InterruptedError:
                raise
            except (OSError,ValueError):
                continue
        self.guard()
        if changes:
            return self.op.reply('partial','Не отменила изменённые или недоступные объекты · '+
                                 ', '.join(c.path for c in changes))
        self.op.state.pop('undo26',None)
        self.op.access.record('Откат','','Выполнено')
        return self.op.reply('ok','Откат проверен.')


def handle(engine,text,state,cancelled,progress):
    text = text.strip().rstrip('?!')
    q = folded(text).rstrip('.')
    try:
        spec = query(text)
    except ValueError as exc:
        engine.outcome='waiting'
        return str(exc)
    archive = _ZIP.fullmatch(text.removesuffix('.'))
    sort = _SORT.fullmatch(q)
    undo = q in ('отмени изменения','отменить изменения','откати изменения','отмени сортировку','отмени распаковку')
    undo=undo or bool(state.get('undo26') and q=='отмени последнее действие'
                      and state.get('undo_request26')==state.get('last_verified'))
    if not engine.tool_root or not engine.access:
        if spec or archive or sort or undo:
            engine.outcome='forbidden'
            return 'Выбери папку в разделе «Доступ».'
        return
    op = Operation(engine,state,cancelled,progress)
    previous = state.get('undo26')
    try:
        from . import workspace26
        if (result:=workspace26.handle(op,text.removesuffix('.'),q)) is not None:
            return result
        if spec:
            return op.search(spec)
        if archive:
            return op.batch(clean(archive[1]),clean(archive[2]) if archive[2] else None)
        if sort or undo:
            return op.batch(undo=undo)
        if 'found26' not in state:
            return
        if (op.key in getattr(engine,'selections',{}) or
                re.match(r'(?:создай|запиши|добавь|перемести|переименуй|удали) ',q)):
            state.pop('selected26',None)
            state.pop('found26',None)
            return
        return op.follow(q)
    except InterruptedError:
        raise
    except (OSError,ValueError,BadZipFile,RuntimeError) as exc:
        current = state.get('undo26')
        if current and current is not previous and current[2]:
            engine.outcome='partial'
            return 'Операция прервана. Проверь папку. Для проверенных шагов доступна команда «Отмени изменения».'
        if isinstance(exc,PermissionError):
            engine.outcome='forbidden'
            return str(exc) if exc.errno is None else 'Нет доступа к папке или файлу.'
        engine.outcome='unavailable'
        if isinstance(exc,FileExistsError):
            return 'Назначение занято. Перезаписи не было.'
        if isinstance(exc,BadZipFile):
            return 'Повреждённый или неподдерживаемый архив ZIP.'
        if isinstance(exc,ValueError) and not isinstance(exc,UnicodeError):
            return str(exc)
        return 'Не удалось проверить файл или папку. Проверь путь и подключение диска.'
    finally:
        if state.get('undo26') and state['undo26'] is not previous and state['undo26'][2]:
            state['undo_request26']=op.task if 'current' in state else None
