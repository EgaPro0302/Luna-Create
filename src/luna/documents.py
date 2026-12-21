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

def extract(path, question):
    words = set(w[:5] for w in re.findall(r'\w{3,}',question.lower()))
    chunks = []
    size = 0
    for label, text in parts(Path(path)):
        size += len(text)
        if size > 2000000:
            raise ValueError("Больше 2 млн символов. Выберите меньший фрагмент.")
        for i in range(0,len(text),480):
            block = text[i:i+480].strip()
            if block:
                rank = sum(w in block.lower() for w in words)
                chunks.append((rank,label,block))
    if not chunks:
        raise ValueError("Нет читаемого текста. Для скана требуется OCR.")
    mode = classify(question)
    if mode == 'summary':
        count = min(5,len(chunks))
        selected = [chunks[round(i*(len(chunks)-1)/max(1,count-1))] for i in range(count)]
    else:
        selected = sorted(chunks,key=lambda x:-x[0])[:(3 if mode=='lookup' else 5)]
    source = Path(path).name + ' · ' + ', '.join(dict.fromkeys(x[1] for x in selected))
    if len(selected)<len(chunks):
        source += ' (фрагменты)'
    body = '\n'.join(f'[{label}] {block}' for _,label,block in selected)
    return source, body
