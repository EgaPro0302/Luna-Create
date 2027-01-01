"""One explicit directory capability per request. Linux dir_fd operations only."""
import codecs
import re
from functools import lru_cache
from dataclasses import dataclass
import ctypes
import fnmatch
import os
import secrets
import stat
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from .documents import parts, DOCUMENTS as FORMATS

ACTIONS = {
    'list_directory': 'Просмотр папки', 'search_files': 'Поиск файлов',
    'read_file': 'Чтение файла', 'create_directory': 'Создание папки',
    'create_file': 'Создание файла', 'write_file': 'Замена содержимого',
    'append_file': 'Добавление текста', 'move_file': 'Перемещение файла',
    'search_content': 'Поиск по содержимому', 'trash_file': 'Перемещение в корзину',
    'rename_file': 'Переименование файла',
}
TEXT = {'.txt', '.md', '.json', '.log', '.csv'}
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@lru_cache(maxsize=4096)
def natural_key(name):
    parts = re.split(r'([0-9]+)',name.casefold())
    parts[1::2] = map(int,parts[1::2])
    return parts,name


def components(path):
    items = path.split('/')
    if (len(items)>24 or any(not s or s.startswith('.') for s in items)
            or '\\' in path or any(unicodedata.category(c).startswith('C') for c in path)):
        raise ValueError('Нужен относительный путь без скрытых каталогов, ссылок и переходов вверх.')
    return items


@contextmanager
def directory(base, names):
    fd = os.dup(base)
    try:
        for name in names:
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def regular(fd, name):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Ссылки и специальные файлы не поддерживаются.')
    return info


def stamp(info):
    # Reading may change atime. Only compare identity and content metadata.
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns


def snapshot(fd, name, info):
    if info.st_size > 20*1024**2:
        raise ValueError('Файл больше 20 МиБ. Используй вложение.')
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd),'rb') as f:
        if stamp(os.fstat(f.fileno())) != stamp(info):
            raise ValueError('Файл изменился. Повтори запрос.')
        data = f.read(info.st_size+1)
        if len(data)!=info.st_size or stamp(os.fstat(f.fileno()))!=stamp(info):
            raise ValueError('Файл изменился во время чтения.')
        return data


def contains_text(fd,name,info,needle,cancelled):
    """Bound memory while validating the entire revision, including after a hit."""
    decoder = codecs.getincrementaldecoder('utf-8-sig')()
    folded = needle.casefold()
    tail = ''
    matched = False
    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),'rb') as stream:
        if stamp(os.fstat(stream.fileno()))!=stamp(info):
            raise ValueError('Файл изменился.')
        remaining = info.st_size
        while remaining:
            if cancelled():
                raise InterruptedError
            chunk = stream.read(min(65536,remaining))
            if not chunk:
                raise ValueError('Файл изменился.')
            remaining -= len(chunk)
            text = decoder.decode(chunk,final=not remaining)
            if not matched:
                window = tail+text.casefold()
                matched = folded in window
                tail = window[-len(folded):]
        if stamp(os.fstat(stream.fileno()))!=stamp(info):
            raise ValueError('Файл изменился.')
    return matched


def validate_root(root):
    root = Path(root)
    if not root.is_absolute() or root.resolve()!=root:
        raise ValueError('Выбери папку без ссылок.')
    for base in (Path.home(),Path('/tmp'),Path('/run/media')/os.environ.get('USER','')):
        if root!=base and root.is_relative_to(base):
            components(str(root.relative_to(base)))
            if root.stat().st_uid==os.getuid() and root.is_dir():
                return root
    raise ValueError('Выбери свою папку внутри домашнего каталога или на съёмном носителе.')


def browse(fd, pattern, cancelled, needle=''):
    rows = []
    budget = 5000
    remaining = 32*1024**2
    skipped = False

    def walk(parent, prefix, depth):
        nonlocal budget, remaining, skipped
        with os.scandir(parent) as entries:
            for item in entries:
                if cancelled():
                    raise InterruptedError
                if budget<=0:
                    return
                budget -= 1
                name = item.name
                try:
                    components(name)
                except ValueError:
                    continue
                if item.is_symlink():
                    continue
                if item.is_dir(follow_symlinks=False):
                    if not pattern:
                        rows.append(prefix+name+'/')
                    elif depth<8:
                        try:
                            with directory(parent,[name]) as child:
                                walk(child,prefix+name+'/',depth+1)
                        except PermissionError:
                            continue
                elif item.is_file(follow_symlinks=False) and fnmatch.fnmatchcase(name.casefold(),pattern.casefold() or '*'):
                    if item.stat(follow_symlinks=False).st_nlink!=1:
                        continue
                    if needle:
                        if Path(name).suffix.lower() not in TEXT:
                            continue
                        try:
                            info = regular(parent,name)
                            if info.st_size>min(remaining,2*1024**2):
                                skipped = True
                                continue
                            remaining -= info.st_size
                            if not contains_text(parent,name,info,needle,cancelled):
                                continue
                        except InterruptedError:
                            raise
                        except (OSError,ValueError):
                            skipped = True
                            continue
                    rows.append(prefix+name)
    walk(fd,'',0)
    rows.sort(key=natural_key)
    limited = len(rows)>100 or budget<=0
    rows = rows[:100]
    if skipped:
        rows.append("… часть файлов пропущена")
    if limited:
        rows.append('… достигнут лимит поиска')
    return '\n'.join(rows) or 'Нет результатов'


@dataclass(frozen=True)
class Receipt:
    root: Path
    path: str
    revision: tuple
    operation: str = 'read_file'
    request_id: str = ''

    @property
    def size(self):
        return self.revision[2]

    @property
    def display_name(self):
        return Path(self.path).name

    @property
    def trusted_path(self):
        return self.root/self.path


def inspect(root, path):
    items = components(path)
    try:
        with directory_root(validate_root(root)) as base, directory(base,items[:-1]) as fd:
            return stamp(regular(fd,items[-1]))
    except OSError as exc:
        raise ValueError('Файл недоступен. Проверь имя, расположение и права.') from exc


def publish(fd, name, data, previous, guard=None):
    temp = '.luna-'+secrets.token_hex(12)
    handle = os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=fd)
    try:
        with os.fdopen(handle,'wb') as stream:
            if previous:
                if previous.st_uid!=os.getuid() or previous.st_mode & 0o7000:
                    raise ValueError('Нельзя безопасно сохранить владельца или специальные права.')
                with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),'rb') as old:
                    if stamp(os.fstat(old.fileno()))!=stamp(previous) or set(os.listxattr(old.fileno()))-{'security.selinux'}:
                        raise ValueError('Файл изменился или содержит дополнительные атрибуты.')
                os.fchown(handle,-1,previous.st_gid)
                os.fchmod(handle,stat.S_IMODE(previous.st_mode))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if guard:
            guard()
        if previous is None:
            os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
        else:
            if stamp(regular(fd,name))!=stamp(previous):
                raise ValueError('Файл изменился после запроса. Повтори операцию.')
            os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd)
            return
    finally:
        try:
            os.unlink(temp,dir_fd=fd)
        except FileNotFoundError:
            pass


def execute(root, tool, path, value, approve, cancelled=lambda:False, expected=None, *, revision=None, line=False, verified=None, observed=None, request_id="", recheck=None, template=None, plan_guard=None):
    if tool not in ACTIONS or not isinstance(path,str) or not isinstance(value,str) or len(value)>8192:
        raise ValueError('Некорректные параметры инструмента.')
    root = validate_root(root)
    listing = tool in ('list_directory','search_files','search_content')
    items = [] if listing and path in ('.','') else components(path)
    if listing and (tool=='search_files' and '/' in value or len(value)>128 or tool!='list_directory' and not value):
        raise ValueError('Укажи маску имени, например *.txt.')
    with directory_root(root) as base, directory(base,items if listing else items[:-1]) as fd:
        name = items[-1] if items else '.'
        suffix = Path(name).suffix.lower()
        info = None
        if tool in ('read_file','write_file','append_file','move_file','rename_file','trash_file'):
            info = regular(fd,name)
            if revision is not None and stamp(info)!=revision:
                raise ValueError('Версия документа изменилась. Прочитай его заново.')
        if not listing and tool!='create_directory':
            if template is not None:
                from .scaffold import FILES
                if (tool!='create_file' or template not in FILES or '/'.join(items[1:])!=template
                        or FILES[template]!=value or not plan_guard):
                    raise ValueError('Файл не соответствует плану проекта.')
            elif suffix not in (FORMATS if tool in ('read_file','move_file','rename_file','trash_file') else TEXT):
                raise ValueError('Неподдерживаемый тип документа. Для записи выбери TXT, MD, CSV, LOG или JSON.')
        moving = tool in ('move_file','rename_file')
        if moving:
            target = components(value)
            if tool=='rename_file':
                if len(target)!=1:
                    raise ValueError('Для переименования укажи только новое имя.')
                target = items[:-1]+target
                value = '/'.join(target)
            if Path(value).suffix.lower()!=suffix:
                raise ValueError('Сохрани исходное расширение документа.')
        preview = str(root/value) if moving else value
        if not approve(ACTIONS[tool],str(root/path),preview):
            raise ValueError('Доступ отклонён. Действие отменено.')
        if cancelled():
            raise InterruptedError
        # The user may have renamed a parent while the permission dialog was open.
        with directory_root(root) as current, directory(current,items if listing else items[:-1]) as check:
            if not os.path.samestat(os.fstat(fd),os.fstat(check)):
                raise ValueError('Папка изменилась. Повтори запрос.')
        if plan_guard:
            plan_guard()
        def guard():
            if cancelled():
                raise InterruptedError
            if recheck and not recheck():
                raise ValueError('Разрешение изменилось. Операция отменена.')

        guard()
        if listing:
            if tool=='search_content':
                return browse(fd,'*',cancelled,value)
            return browse(fd,value if tool=='search_files' else '',cancelled)
        if tool=='trash_file':
            from PySide6.QtCore import QFile
            if stamp(regular(fd,name))!=stamp(info):
                raise ValueError('Файл изменился.')
            guard()
            ok = QFile.moveToTrash(str(root/path))
            if not ok or os.path.lexists(root/path):
                raise ValueError('Не удалось переместить файл в корзину. Прямое удаление запрещено.')
            return 'В корзине · '+path
        if expected is not None and snapshot(fd,name,info)!=expected:
            raise ValueError('Документ изменился после чтения. Запись отменена.')
        if tool=='read_file':
            data = snapshot(fd,name,info)
            if observed:
                observed(Receipt(root,path,stamp(info)))
            if suffix in TEXT:
                try:
                    return data.decode('utf-8')
                except UnicodeDecodeError:
                    pass
            with tempfile.TemporaryDirectory() as tmp:
                copy = Path(tmp)/('document'+suffix)
                copy.write_bytes(data)
                result = ''
                for _,line in parts(copy,cancelled):
                    result += line+'\n'
                    if len(result)>3000:
                        return result[:3000]+'\n[Показано начало документа]'
                return result.rstrip('\n') or '[Пусто]'
        if tool=='create_directory':
            guard()
            os.mkdir(name,0o700,dir_fd=fd)
            with directory(fd,[name]):
                os.fsync(fd)
        elif moving:
            with directory(base,target[:-1]) as dest:
                rename = ctypes.CDLL(None,use_errno=True).renameat2
                if stamp(regular(fd,name))!=stamp(info):
                    raise ValueError('Файл изменился.')
                guard()
                if rename(fd,os.fsencode(name),dest,os.fsencode(target[-1]),1):  # RENAME_NOREPLACE
                    err = ctypes.get_errno()
                    raise OSError(err,os.strerror(err))
                if not os.path.samestat(info,regular(dest,target[-1])) or os.path.lexists(root/path):
                    raise ValueError('Не удалось подтвердить перенос.')
                if observed:
                    observed(Receipt(root,value,stamp(regular(dest,target[-1])),tool,request_id))
            return f'{path} → {value}'
        else:
            data = value.encode()
            if tool=='append_file':
                original = snapshot(fd,name,info)
                original.decode('utf-8')
                if line and original and not original.endswith((b'\n',b'\r')):
                    data = (b'\r\n' if b'\r\n' in original else b'\n')+data
                data = original+data
            if len(data)>20*1024**2:
                raise ValueError('Превышен размер файла.')
            if cancelled():
                raise InterruptedError
            with directory_root(root) as current, directory(current,items[:-1]) as check:
                if not os.path.samestat(os.fstat(fd),os.fstat(check)) or recheck and not recheck():
                    raise ValueError('Папка или разрешение изменились. Запись отменена.')
            publish(fd,name,data,info,guard)
            try:
                os.fsync(fd)
                with directory_root(root) as current, directory(current,items[:-1]) as check:
                    if not os.path.samestat(os.fstat(fd),os.fstat(check)):
                        raise ValueError
                    actual = regular(check,name)
                    if snapshot(check,name,actual)!=data or stamp(actual)!=stamp(regular(check,name)):
                        raise ValueError
                    if verified:
                        verified(Receipt(root,path,stamp(actual),tool,request_id))
            except (OSError,ValueError) as exc:
                raise ValueError('Проверка записи не завершена после публикации. Проверь его перед повтором.') from exc
        return f'{ACTIONS[tool]} · {path} · готово'


@contextmanager
def directory_root(root):
    fd = os.open('/',DIR)
    try:
        with directory(fd,root.parts[1:]) as base:
            yield base
    finally:
        os.close(fd)


class DestinationExists(ValueError):
    """No destination was published by this operation."""


def copy_document(engine,source,target,cancelled,progress,*,expected=None):
    """Copy one supported document without replacing a destination or following links."""
    root = validate_root(engine.tool_root)
    access = engine.access
    generation = access.generation
    src,dst = components(source),components(target)
    suffix = Path(source).suffix.casefold()
    if suffix not in FORMATS or Path(target).suffix.casefold()!=suffix:
        raise ValueError('Укажи два имени документов с одинаковым расширением.')

    def check():
        if cancelled():
            raise InterruptedError
        if generation!=access.generation or not all(access.allows(root,t) for t in ('read_file','create_file')):
            raise ValueError('Для копирования нужны чтение и запись в выбранной папке.')

    state = 'Не завершено'
    published = False
    try:
        check()
        progress('','Чтение оригинала')
        with directory_root(root) as base, directory(base,src[:-1]) as a, directory(base,dst[:-1]) as b:
            info = regular(a,src[-1])
            if expected is not None and list(stamp(info))!=expected:
                raise ValueError('Оригинал изменился перед копированием.')
            data = snapshot(a,src[-1],info)
            progress('','Создание копии')
            check()
            with directory_root(root) as current, directory(current,dst[:-1]) as dest:
                if not os.path.samestat(os.fstat(b),os.fstat(dest)) or inspect(root,source)!=stamp(info):
                    raise ValueError('Оригинал или папка назначения изменились.')
                publish(dest,dst[-1],data,None,check)
                published = True
                os.fsync(dest)
            with directory_root(root) as current, directory(current,dst[:-1]) as dest:
                new = regular(dest,dst[-1])
                if snapshot(dest,dst[-1],new)!=data or inspect(root,source)!=stamp(info):
                    raise ValueError('Не удалось подтвердить совпадение копии и оригинала.')
                engine.receipt = Receipt(root,target,stamp(new),'copy_file',engine.request_id)
            state = 'Выполнено'
            return 'Копия проверена · '+target
    except FileExistsError as exc:
        raise DestinationExists('Целевой файл уже существует. Перезаписи не было.') from exc
    except OSError as exc:
        if isinstance(exc,InterruptedError):
            raise
        raise ValueError('Копия создана, проверка не завершена.' if published else
                         'Не удалось создать копию. Проверь пути и доступ.') from exc
    finally:
        access.record('Копирование документа',target,state)
