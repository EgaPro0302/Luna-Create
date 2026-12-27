"""Page-oriented extraction. Raster data stays in a private temporary directory."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from pypdf import PdfReader

INSTALL = ('Для сканов нужны Poppler и Tesseract. В Fedora установи их командой '
           'sudo dnf install poppler-utils tesseract tesseract-langpack-rus tesseract-langpack-eng')


def run(args, cancelled):
    from .metrics import span
    with span('ocr' if Path(args[0]).name=='tesseract' else 'pdf_render'):
        return _run(args,cancelled)


def _run(args,cancelled):
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env={**os.environ, 'OMP_THREAD_LIMIT':'2'}) as process:
        deadline = time.monotonic()+90
        try:
            while True:
                if cancelled():
                    raise InterruptedError
                if time.monotonic() > deadline:
                    raise ValueError('Превышено время распознавания страницы.')
                try:
                    output, error = process.communicate(timeout=.12)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        if process.returncode or b'Failed loading language' in error:
            raise ValueError('Не удалось распознать страницу. '+INSTALL)
        return output.decode('utf-8',errors='replace')


def recognize(path, number, cancelled):
    if not all(shutil.which(exe) for exe in ('pdftoppm','tesseract')):
        raise ValueError(INSTALL)
    with tempfile.TemporaryDirectory(prefix='luna-ocr-') as tmp:
        base = str(Path(tmp)/'page')
        run(['pdftoppm','-f',str(number),'-l',str(number),'-singlefile',
             '-scale-to','2600','-png',str(path.resolve()),base],cancelled)
        return run(['tesseract',base+'.png','stdout','-l','rus+eng'],cancelled)


def resume_ocr(path,number,cancelled,progress,checkpoint):
    if not checkpoint:
        return recognize(path,number,cancelled)
    db,stamp = checkpoint
    row = db.execute('SELECT body FROM ocr_progress WHERE path=? AND stamp=? AND page=?',
                     (str(path),stamp,number)).fetchone()
    if row and isinstance(row[0],str) and row[0].strip():
        progress(f'Восстановлена страница {number}')
        return row[0]
    text = recognize(path,number,cancelled)
    if text.strip() and len(text)<=8000000:
        with db:
            db.execute('INSERT OR REPLACE INTO ocr_progress VALUES(?,?,?,?)',
                       (str(path),stamp,number,text))
    return text


def pages(path, cancelled, progress, checkpoint=None):
    try:
        with path.open('rb') as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted and not reader.decrypt(''):
                raise ValueError('PDF защищён паролем. Открой копию без пароля.')
            count = len(reader.pages)
            for i,page in enumerate(reader.pages,1):
                if cancelled():
                    raise InterruptedError
                if i==1 or i==count or i%max(1,count//100)==0:
                    progress(f'Страница {i} / {count}')
                label = f'стр. {i}'
                try:
                    text = page.extract_text(extraction_mode='layout')
                except Exception:
                    text = page.extract_text()
                if not text.strip() and page.get_contents() is not None:
                    progress(f'OCR · {i} / {count}')
                    text = resume_ocr(path,i,cancelled,progress,checkpoint)
                    label += ' (OCR)'
                    if not text.strip():
                        text = '[OCR не распознал страницу. Проверь оригинал.]'
                yield label,text
    except (InterruptedError,ValueError):
        raise
    except Exception as exc:
        raise ValueError('Не удалось открыть PDF. Проверь, не повреждён ли файл.') from exc
