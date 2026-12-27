import re, json, zipfile
from collections import OrderedDict
from threading import Lock
from pathlib import Path
from .router import classify

DOCUMENTS = '.md .txt .log .json .csv .pdf .docx .xlsx'.split()
IMAGES = '.png .jpg .jpeg .webp'.split()
FORMATS = DOCUMENTS + IMAGES + '.py .go .rs .js .ts .cpp .h .toml .yaml .yml .sql'.split()

def parts(path, cancelled=lambda:False, progress=lambda _:None, checkpoint=None):
    ext = path.suffix.lower()
    if ext not in FORMATS or not path.is_file() or path.stat().st_size > (100 if ext==".pdf" else 20)*1024**2:
        raise ValueError("Допустимый размер PDF — 100 МиБ, остальных документов — 20 МиБ.")
    if ext in IMAGES:
        from PySide6.QtGui import QImageReader
        from .pdf_reader import run
        import shutil
        import tempfile
        reader = QImageReader(str(path))
        size = reader.size()
        if (bytes(reader.format()) not in (b'png',b'jpeg',b'webp') or size.isEmpty()
                or size.width()*size.height()>20000000):
            raise ValueError('Нужен PNG, JPEG или WebP до 20 мегапикселей.')
        if not shutil.which('tesseract'):
            raise ValueError('Для текста на изображениях нужен Tesseract.')
        progress('Распознавание изображения')
        with tempfile.TemporaryDirectory(prefix='luna-image-') as tmp:
            safe = str(Path(tmp)/'page.png')
            reader.setAutoTransform(True)
            if not reader.read().save(safe,'PNG'):
                raise ValueError('Не удалось декодировать изображение.')
            text = run(['tesseract',safe,'stdout','-l','rus+eng'],cancelled).strip()
        if not text:
            raise ValueError('На изображении не распознан текст. Для графики нужен визуальный анализ.')
        yield 'изображение · OCR',text
        return
    if ext in ('.docx','.xlsx'):
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 80*1024**2:
                raise ValueError("Слишком большой объём распакованных данных.")
    if ext == '.pdf':
        from .pdf_reader import pages
        yield from pages(path,cancelled,progress,checkpoint)
    elif ext == '.docx':
        from docx import Document
        from docx.text.paragraph import Paragraph
        paragraph = table = 0
        for item in Document(path).iter_inner_content():
            if isinstance(item,Paragraph):
                paragraph += 1
                yield f'абз. {paragraph}', item.text
            else:
                table += 1
                heading = ''
                for j,row in enumerate(item.rows,1):
                    line = ' | '.join(c.text for c in row.cells)
                    if j==1:
                        heading = line
                    elif len(heading)<=140 and heading.strip(' |'):
                        line = 'Первая строка: '+heading+'\n'+line
                    yield f'табл. {table}, ряд {j}', line
    elif ext == '.xlsx':
        from contextlib import ExitStack, closing
        from openpyxl import load_workbook
        with ExitStack() as stack:
            values, formulas = (stack.enter_context(closing(load_workbook(
                path,read_only=True,data_only=flag))) for flag in (True,False))
            for sheet in values:
                progress('Лист · '+sheet.title[:24])
                for i,(row,raw) in enumerate(zip(sheet.rows,formulas[sheet.title].rows),1):
                    if cancelled():
                        raise InterruptedError
                    cells = []
                    for cell,original in zip(row,raw):
                        if cell.value is not None:
                            cells.append(str(cell.value))
                        elif original.data_type=='f':
                            cells.append(f'[{original.coordinate}: формула без результата]')
                        else:
                            cells.append('')
                    if any(cells):
                        yield f'{sheet.title}, ряд {i}', ' | '.join(cells)
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('cp1251')
        if '\x00' in text:
            raise ValueError("Это не текстовый файл.")
        if ext == '.json':
            json.loads(text)
        for n,line in enumerate(text.splitlines(),1):
            yield f'строка {n}', line

def segments(text):
    """Prefer paragraph, sentence, row and word boundaries inside a single source unit."""
    start = 0
    while len(text)-start>560:
        window = text[start:start+560]
        for pattern in (r'\n\s*\n',r'\n',r'(?<=[.!?])\s+',r'\s+'):
            ends = [m.end() for m in re.finditer(pattern,window) if m.end()>=280]
            if ends:
                end = start+ends[-1]
                break
        else:
            end = start+560
        yield text[start:end].strip()
        start = end if text[end-1].isspace() else end-64
    yield text[start:].strip()


def stamp(path):
    stat = path.stat()
    return f'{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:5'


def read_chunks(path, cancelled=lambda:False, progress=lambda _:None, checkpoint=None):
    size = 0
    chunks = []
    for label,text in parts(path,cancelled,progress,checkpoint):
        if cancelled():
            raise InterruptedError()
        size += len(text)
        if size > 8000000:
            raise ValueError("Слишком большой документ. Выберите меньший фрагмент.")
        for block in segments(text):
            if cancelled():
                raise InterruptedError
            if block:
                if len(chunks)>=50000:
                    raise ValueError('В документе больше 50 000 фрагментов.')
                chunks.append((label,block))
    if not chunks:
        raise ValueError("Нет читаемого текста. Для скана требуется OCR.")
    return chunks


def indexed(path, cache, cancelled, progress):
    import sqlite3
    if not cache:
        return read_chunks(path,cancelled,progress)
    stat = path.stat()
    version = stamp(path)
    db = sqlite3.connect(cache)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY,stamp TEXT, chunks TEXT)')
        row = db.execute('SELECT chunks FROM docs WHERE path=? AND stamp=?',(str(path),version)).fetchone()
        if row:
            progress("Читаю индекс…")
            try:
                data = json.loads(row[0])
                if isinstance(data,list) and data and all(isinstance(pair,list) and len(pair)==2
                        and all(isinstance(x,str) and x for x in pair) for pair in data):
                    return [tuple(pair) for pair in data]
            except (TypeError,ValueError):
                pass
            progress('Перестраиваю повреждённый индекс…')
        checkpoint = None
        if path.suffix.casefold()=='.pdf':
            db.execute('''CREATE TABLE IF NOT EXISTS ocr_progress(
                path TEXT, stamp TEXT, page INTEGER, body TEXT, PRIMARY KEY(path,page))''')
            with db:
                db.execute('DELETE FROM ocr_progress WHERE path=? AND stamp!=?',(str(path),version))
            checkpoint = db,version
        chunks = read_chunks(path,cancelled,progress,checkpoint)
        if cancelled():
            raise InterruptedError
        now = path.stat()
        if now.st_ctime_ns != stat.st_ctime_ns or now.st_ino != stat.st_ino:
            raise ValueError('Документ изменился при чтении. Повторите запрос.')
        with db:
            if checkpoint:
                db.execute('DELETE FROM ocr_progress WHERE path=?',(str(path),))
            db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?)',
                       (str(path),version,json.dumps(chunks,ensure_ascii=False)))
        return chunks
    finally:
        db.close()


_results = OrderedDict()
_results_lock = Lock()


def ranked(path, question, cache=None, cancelled=lambda:False, progress=lambda _:None):
    if cancelled():
        raise InterruptedError
    path = Path(path).resolve(strict=True)
    if not cache or len(question)>2048:
        return _ranked(path,question,cache,cancelled,progress)
    db = Path(cache).resolve()
    key = db,path,stamp(path),question
    if db.is_file():
        rev = stamp(db)
        with _results_lock:
            entry = _results.get(key)
            if entry and entry[0]==rev:
                _results.move_to_end(key)
                return list(entry[1]),entry[2]
    rows,total = _ranked(path,question,cache,cancelled,progress)
    if cancelled():
        raise InterruptedError
    if stamp(path)!=key[2]:
        raise ValueError('Документ изменился при чтении. Повторите запрос.')
    if db.is_file() and sum(len(a)+len(b) for a,b in rows)<=16384:
        with _results_lock:
            _results[key] = stamp(db),tuple(rows),total
            if len(_results)>16:
                _results.popitem(last=False)
    return rows,total


def _ranked(path, question, cache=None, cancelled=lambda:False, progress=lambda _:None):
    from .memory import terms
    path = Path(path).resolve(strict=True)
    if path.suffix.lower()==".txt":
        from .text_index import search
        return search(path,question,cache,cancelled,progress)
    words = terms(question)
    chunks = indexed(path,cache,cancelled,progress)
    total = len(chunks)
    missed = [label for label,body in chunks if body.startswith('[OCR не распознал страницу.')]
    if missed:
        chunks = [pair for pair in chunks if pair[0] not in set(missed)]
        if not chunks:
            raise ValueError('OCR не распознал текст. Проверь качество скана.')
    mode = classify(question)
    target = re.search(r'\b(стр(?:аниц[аеуы]?)?\.?|ряд[еу]?|строк[аеуы]?)\s*№?\s*(\d+)\b',question,re.I)
    if target:
        kind,number = target.groups()
        unit = 'ряд' if kind.lower().startswith('ряд') else 'строка' if kind.lower().startswith('строк') else 'стр.'
        exact = re.compile(r'(?<!\w)'+re.escape(unit)+' '+number+r'\b')
        matches = [pair for pair in chunks if exact.search(pair[0])]
        if matches:
            chunks = matches
        else:
            raise ValueError('В документе нет читаемого текста по указанному номеру.')
    if mode=='summary':
        count = min(8,len(chunks))
        selected = [chunks[round(i*(len(chunks)-1)/max(1,count-1))] for i in range(count)]
    else:
        from heapq import nlargest
        def score(pair):
            if cancelled():
                raise InterruptedError
            label,text = pair
            return 2*len(words & terms(text)) + len(words & terms(label))
        selected = nlargest(4 if mode=='lookup' else 6,chunks,key=score)
        matches = [pair for pair in selected if score(pair)]
        if cache and len(chunks)>1 and (len(chunks)<=256 or not matches) and not target and not any(c.isdigit() for c in question):
            import sqlite3
            from contextlib import closing
            from .semantic import order,LIMIT
            pool = chunks if len(chunks)<=LIMIT else matches+chunks[::(len(chunks)+LIMIT-1)//LIMIT][:LIMIT-len(matches)]
            with closing(sqlite3.connect(cache)) as db:
                ids = order(db,path,pool,question,cancelled,progress)
            selected = list(dict.fromkeys(matches+[pool[i] for i in ids[:2 if matches else 4]]))
        elif matches:
            selected = matches
    if missed:
        label,text = selected[0]
        selected[0] = (label+' · OCR без текста на '+', '.join(missed[:4])+f' (всего {len(missed)})',text)
    return selected,total


def extract(path,question):
    selected,total = ranked(path,question)
    source = Path(path).name+' · '+', '.join(dict.fromkeys(x[0] for x in selected))
    if len(selected)<total:
        source += ' (фрагменты)'
    return source,'\n'.join(f'[{label}] {block}' for label,block in selected)


def documents(paths, question, cache, cancelled, progress=lambda *_:None):
    groups = []
    for path in paths:
        if cancelled():
            raise InterruptedError
        progress(str(path),'Чтение…')
        try:
            rows,total = ranked(path,question,cache,cancelled,lambda state:progress(str(path),state))
        except InterruptedError:
            raise
        except Exception as exc:
            if cancelled():
                raise InterruptedError from exc
            reason = str(exc) if isinstance(exc,ValueError) else 'Не удалось прочитать документ.'
            if isinstance(exc,FileNotFoundError):
                reason = 'Файл не найден. Уберите вложение или выберите его заново.'
            if isinstance(exc,PermissionError):
                reason = 'Нет доступа к файлу.'
            if isinstance(exc,UnicodeError):
                reason = 'Не удалось прочитать кодировку. Сохраните документ в UTF-8.'
            raise ValueError(f'{Path(path).name}: {reason}') from exc
        name = Path(path).name
        if sum(Path(p).name==name for p in paths)>1:
            name = str(path)
        progress(str(path),f'Готово · {total} блок.' if total>1 else 'Готово')
        groups.append((name,rows,total))
    return groups
