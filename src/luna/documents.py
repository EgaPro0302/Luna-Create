import re, json, zipfile
from pathlib import Path
from .router import classify

FORMATS = '.md .txt .log .json .csv .pdf .docx .xlsx'.split()

def parts(path):
    ext = path.suffix.lower()
    if ext not in FORMATS or not path.is_file() or path.stat().st_size > 20*1024**2:
        raise ValueError("Выберите поддерживаемый документ до 20 МБ.")
    if ext in ('.docx','.xlsx'):
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 80*1024**2:
                raise ValueError("Слишком большой объём распакованных данных.")
    if ext == '.pdf':
        from pypdf import PdfReader
        for n,page in enumerate(PdfReader(path).pages,1):
            yield f'стр. {n}',page.extract_text()
    elif ext == '.docx':
        from docx import Document
        doc = Document(path)
        for i,p in enumerate(doc.paragraphs,1):
            yield f'абз. {i}', p.text
        for i,table in enumerate(doc.tables,1):
            for j,row in enumerate(table.rows,1):
                yield f'табл. {i}, ряд {j}', ' | '.join(c.text for c in row.cells)
    elif ext == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path,read_only=True,data_only=True)
        try:
            for sheet in book:
                for i,row in enumerate(sheet.values,1):
                    yield f'{sheet.title}, ряд {i}', ' | '.join(str(c) if c is not None else '' for c in row)
        finally:
            book.close()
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

def read_chunks(path, cancelled=lambda:False):
    size = 0
    chunks = []
    for label,text in parts(path):
        if cancelled():
            raise InterruptedError()
        size += len(text)
        if size > 2000000 or len(chunks)>50000:
            raise ValueError("Слишком большой документ. Выберите меньший фрагмент.")
        for i in range(0,len(text),480):
            block = text[i:i+480].strip()
            if block:
                chunks.append((label,block))
    if not chunks:
        raise ValueError("Нет читаемого текста. Для скана требуется OCR.")
    return chunks


def indexed(path, cache, cancelled):
    import sqlite3
    if not cache:
        return read_chunks(path,cancelled)
    stat = path.stat()
    stamp = f'{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:1'
    db = sqlite3.connect(cache)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY,stamp TEXT, chunks TEXT)')
        row = db.execute('SELECT chunks FROM docs WHERE path=? AND stamp=?',(str(path),stamp)).fetchone()
        if row:
            return [tuple(pair) for pair in json.loads(row[0])]
        chunks = read_chunks(path,cancelled)
        if path.stat().st_mtime_ns != stat.st_mtime_ns:
            raise ValueError('Документ изменился при чтении. Повторите запрос.')
        with db:
            db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?)',
                       (str(path),stamp,json.dumps(chunks,ensure_ascii=False)))
        return chunks
    finally:
        db.close()


def ranked(path, question, cache=None, cancelled=lambda:False):
    from .memory import terms
    path = Path(path).resolve(strict=True)
    if path.suffix.lower()==".txt":
        from .text_index import search
        return search(path,question,cache,cancelled)
    words = terms(question)
    chunks = indexed(path,cache,cancelled)
    mode = classify(question)
    if mode=='summary':
        count = min(8,len(chunks))
        selected = [chunks[round(i*(len(chunks)-1)/max(1,count-1))] for i in range(count)]
    else:
        selected = sorted(chunks,key=lambda x:-len(words & terms(x[1])))[:(4 if mode=='lookup' else 6)]
    return selected,len(chunks)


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
            rows,total = ranked(path,question,cache,cancelled)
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
