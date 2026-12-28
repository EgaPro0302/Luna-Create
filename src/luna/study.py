"""Read one exercise on an explicit attachment. No portal or persistent index."""
from pathlib import Path
import os
import re
import tempfile
import csv
import io

from .arithmetic import answer,calculate
from .documents import IMAGES
from .metrics import current,span

REQUEST = re.compile(r'реши(?: только)?(?: пример| задание| задачу)?(?: (?:номер |№ ?)?(\d{1,4}|шестую|шестое))?(?: (?:на|по|с) (?:фото|снимку|картинке))?',re.I)
ROW = re.compile(r'^\s*(?:(?:№\s*)?(\d{1,4})[.)]\s+)?(.+?)\s*$')


def choose(lines,number):
    rows = []
    for line in lines.splitlines():
        match = ROW.fullmatch(line)
        if match and (not number or number==match[1]):
            rows.append(match[2].removesuffix('=').strip())
    return rows[0] if len(rows)==1 else ''


def agrees(expression,candidate):
    """Compare transcriptions. Any supplied result must also pass exact local arithmetic."""
    if len(candidate)>1024 or candidate.count('=')>1:
        return False

    def canonical(value):
        value=value.strip().replace('×','*').replace('÷','/').replace('−','-')
        if not re.fullmatch(r'[0-9+*/().,^\- \t\u00a0\u202f]+',value):
            return None
        # Layout spaces cannot turn two numbers into one or two symbols into a power.
        if re.search(r'[0-9.,]\s+[0-9.,]|\*\s+\*',value):
            return None
        return re.sub(r'\s+','',value)

    lhs,_,rhs=candidate.partition('=')
    source=canonical(expression)
    if not source or canonical(lhs)!=source:
        return False
    rhs=rhs.strip()
    if rhs in ('','?'):
        return True
    if not re.fullmatch(r'-?(?:0|[1-9][0-9]{0,199})',rhs):
        return False
    try:
        return calculate(source)==rhs
    except (ValueError,SyntaxError,ZeroDivisionError,OverflowError,RecursionError):
        return False


def solve(engine,paths,question,cancelled,progress):
    from PySide6.QtGui import QImageReader,QTransform
    from .pdf_reader import run
    from .vision import VisionEngine,encode,prepare
    if len(paths)!=1 or Path(paths[0]).suffix.lower() not in IMAGES:
        return
    match = REQUEST.fullmatch(question.strip(' !?.'))
    if not match:
        return
    number = match[1]
    if number in ('шестую','шестое'):
        number = '6'
    path = Path(paths[0])
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if (path.stat().st_size>20*1024**2 or bytes(reader.format()) not in (b'png',b'jpeg',b'webp')
            or size.isEmpty() or size.width()*size.height()>20000000):
        raise ValueError('Нужен PNG, JPEG или WebP до 20 мегапикселей и 20 МиБ.')
    image = reader.read()
    if image.isNull():
        raise ValueError('Не удалось декодировать изображение.')
    progress('','Читаю условие задания')
    with tempfile.TemporaryDirectory() as tmp:
        safe = str(Path(tmp)/'exercise.png')
        for angle in (0,90,270,180):
            if cancelled():
                raise InterruptedError
            page = image.transformed(QTransform().rotate(angle)) if angle else image
            if not page.save(safe,'PNG'):
                raise ValueError('Не удалось подготовить изображение.')
            tsv = run(['tesseract',safe,'stdout','-l','rus+eng','--psm','6','tsv'],cancelled)
            lines = {}
            for row in csv.DictReader(io.StringIO(tsv),delimiter='\t',quoting=csv.QUOTE_NONE):
                if (row.get('text') or '').strip():
                    key = tuple(row[k] for k in ('block_num','par_num','line_num'))
                    lines.setdefault(key,[]).append(row)
            choices = []
            for line in lines.values():
                expression = choose(' '.join(r['text'] for r in line),number)
                if expression:
                    choices.append((expression,line))
            if len(choices)!=1:
                continue
            expression,line = choices[0]
            if expression and re.fullmatch(r'[0-9+*/×÷−()., ^-]+',expression) and answer(expression):
                top = max(0,min(int(r['top']) for r in line)-40)
                bottom = min(page.height(),max(int(r['top'])+int(r['height']) for r in line)+40)
                left,right=0,page.width()
                if (os.getenv('LUNA_SYNTHETIC')=='1' and os.getenv('LUNA_ROI_LAB')=='1'
                        and all(float(r['conf'])>=85 for r in line)):
                    left=max(0,min(int(r['left']) for r in line)-48)
                    right=min(page.width(),max(int(r['left'])+int(r['width']) for r in line)+48)
                page = page.copy(left,top,right-left,bottom-top)
                break
        else:
            return 'Не могу уверенно прочитать номер, числа и знак. Пришли крупный фрагмент одного задания.'
    # Verify independently before computing. Never interpret a model reply as an action.
    progress('','Сверяю числа и знаки по изображению')
    prompt = ('Перепиши только арифметическое выражение '+('из задания №'+number if number else 'на фото')+
              '. Без номера, знака равенства, ответа и пояснений. Степень обозначь ^. Если знак не виден, верни ?.')
    try:
        prepare(engine,cancelled)
        candidate = VisionEngine(engine).respond([encode(page,1280)],prompt,progress,cancelled,streaming=False,attachment=True)
    except ValueError:
        return 'Не получилось сверить знаки по изображению. Напиши выражение текстом.'
    if cancelled():
        raise InterruptedError
    if number:
        candidate = re.sub(r'^'+re.escape(number)+r'[.)]\s+', '',candidate.strip())
    if not agrees(expression,candidate):
        return 'Проверь числа и знаки. На фото удалось прочитать «'+expression+'». Это верно?'
    if trace:=current.get():
        trace.route='attachment_ocr_vlm_arithmetic'
    progress('','Считаю локально по сверенному выражению')
    with span('local_arithmetic'):
        return ('Задание №'+number+'\n' if number else '')+answer(expression)
