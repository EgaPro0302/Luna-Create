"""One explicit public document or unsent draft, published into a selected folder."""
from email.message import EmailMessage
from email.policy import SMTP
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlsplit

from . import file_tools as files, web


MIME = {'.txt': 'text/plain', '.json': 'application/json', '.pdf': 'application/pdf'}
DOWNLOAD = re.compile(
    r'(?:скачай|загрузи) (?:файл )?(https://\S+)'
    r'(?: (?:как|под именем) (.+))?', re.I)
EXPORT = re.compile(
    r'(?:сохрани|экспортируй) (?:письмо|черновик(?: письма)?)'
    r'(?: в (?:файл|eml))?(?: (?:как|под именем) (.+))?', re.I)


def _name(value, suffix):
    if value.startswith('«') and value.endswith('»'):
        value = value[1:-1]
    # One visible leaf with a single extension. Ignore Content-Disposition.
    if (not re.fullmatch(r'[\w-][\w -]{0,88}\.[a-zA-Z]{3,4}', value)
            or Path(value).suffix.lower() != suffix or len(value.encode()) > 240):
        raise ValueError('Укажи одно имя с расширением ' + suffix + ' в выбранной папке.')
    return value


def _source(url):
    if not web.safe_url(url) or not url.isascii():
        raise ValueError('Подходит только прямая публичная ссылка HTTPS.')
    item = urlsplit(url)
    parts = item.path.split('/')[1:]
    if (item.query or item.fragment or not parts or any(
            not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*', p) for p in parts)
            or re.search(r'(?:token|secret|password|api[-_]?key|session)', item.path, re.I)):
        raise ValueError('Укажи прямую ссылку без параметров, ключей и переадресации.')
    suffix = Path(parts[-1]).suffix.lower()
    if suffix not in MIME:
        raise ValueError('Можно скачать TXT, JSON или PDF до 512 000 байт. Запуска файлов нет.')
    return item, _name(parts[-1], suffix), suffix


def _validate(data, suffix):
    if not data or len(data) > 512000:
        raise ValueError('Нужен непустой документ до 512 000 байт.')
    if suffix == '.pdf':
        if not (data.startswith(b'%PDF-') and data.rstrip().endswith(b'%%EOF')):
            raise ValueError('Не удалось подтвердить формат PDF.')
        return
    try:
        text = data.decode('utf-8-sig')
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', text):
            raise ValueError
        if suffix == '.json':
            json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError('Ожидался текст UTF-8 в запрошенном формате.') from None


def _eml(draft):
    msg = EmailMessage(policy=SMTP)
    msg['To'] = draft.recipient
    msg['X-Unsent'] = '1'
    msg.set_content(draft.body, subtype='plain', charset='utf-8', cte='base64')
    return msg.as_bytes()


def _save(e, state, cancelled, progress, name, draft=None, source=None):
    if not e.tool_root:
        e.outcome = 'waiting'
        return 'Выбери папку для сохранения.'
    root = files.validate_root(e.tool_root)
    access = e.access
    generation = access.generation
    request = e.request_id
    app = 'luna'
    consumed = set()

    def check():
        if (cancelled() or e.access is not access or access.generation != generation
                or e.request_id != request or str(e.tool_root) != str(root)
                or (draft and state.get('draft26') != draft)):
            raise InterruptedError

    def allowed(consume=False):
        check()
        for category, tool in (('list','list_directory'), ('read','read_file'), ('write','create_file')):
            verdict = access.decision(category, app, root, task=request, consume=consume)
            if verdict is False or (verdict is None and category not in consumed and not access.allows(root,tool)):
                return False
            if consume and verdict:
                consumed.add(category)
        if source and (web.mode(access) not in ('ask','auto') or
                       access.decision('network',app,task=request) is False):
            return False
        return True

    if not allowed():
        e.outcome = 'forbidden'
        return ('Нужны список, чтение и запись в выбранной папке'
                + (' и доступ Luna к сети.' if source else '.'))
    with files.directory_root(root) as folder:
        def guard():
            if (not allowed() or not os.path.samestat(files.validate_root(root).stat(), os.fstat(folder))):
                raise InterruptedError

        def absent():
            guard()
            try:
                os.stat(name,dir_fd=folder,follow_symlinks=False)
            except FileNotFoundError:
                return
            raise FileExistsError

        absent()
        if source:
            action = 'Скачать один файл без открытия?'
            detail = source[0].geturl() + '\nСайт увидит сетевой адрес. Перезаписи и перенаправлений нет.'
        else:
            action = 'Сохранить письмо как черновик EML без отправки?'
            detail = draft.recipient + '\n\n' + draft.body
        if not e.approve or not e.approve(action,str(root / name),detail):
            e.outcome = 'cancelled'
            return 'Сохранение отменено.'
        absent()
        if source:
            item, _, suffix = source
            if access.decision('network',app,task=request,consume=True) is False:
                raise InterruptedError
            deadline = monotonic() + 15
            def ready():
                check()
                if monotonic() >= deadline:
                    raise TimeoutError
            progress('', 'Загрузка документа без открытия')
            guard()
            e.effect_requested = True
            data = web.download(item.hostname,item.path,ready,MIME[suffix])
            ready()
            _validate(data,suffix)
        else:
            data = _eml(draft)
        progress('', 'Проверка назначения и запись')
        absent()
        if not allowed(consume=True):
            raise InterruptedError
        # The download permission is consumed at GET, not a second time here.
        guard()
        e.effect_requested = True
        files.publish(folder,name,data,None,guard=guard)
        e.outcome = 'unknown'
        guard()
        info = files.regular(folder,name)
        if files.snapshot(folder,name,info) != data:
            return 'Содержимое после записи не подтверждено. Проверь файл вручную.'
        guard()
        if files.stamp(files.regular(folder,name)) != files.stamp(info):
            return 'Файл изменился после записи. Повтора не было.'
        e.outcome = 'ok'
        return (('Скачала и проверила без запуска' if source else 'Сохранила черновик без отправки')
                + f' · {name} · {len(data)} Б.')


def handle(e,text,state,cancelled,progress):
    download = DOWNLOAD.fullmatch(text)
    export = EXPORT.fullmatch(text)
    if not (download or export):
        return
    try:
        if download:
            source = _source(download[1])
            name = _name(download[2] or source[1],source[2])
            return _save(e,state,cancelled,progress,name,source=source)
        draft = state.get('draft26')
        if not draft:
            e.outcome = 'waiting'
            return 'Сначала подготовь письмо в этом чате.'
        name = _name(export[1] or 'Черновик.eml','.eml')
        return _save(e,state,cancelled,progress,name,draft=draft)
    except InterruptedError:
        raise
    except FileExistsError:
        e.outcome = 'waiting'
        return 'Имя занято. Укажи другое имя. Существующий файл не заменяла.'
    except (OSError,ValueError,HTTPException) as exc:
        if e.outcome == 'unknown':
            return 'Проверка после записи не удалась. Проверь файл вручную. Повтора не было.'
        e.outcome = 'unavailable'
        if type(exc) is ValueError:
            return str(exc)
        return 'Не удалось получить или сохранить документ. Проверь доступность источника и папки.'
