"""Local processing of a single, already permitted frame. Never dispatch OCR text."""
from .metrics import span
import csv
import io
import os
import re
import shutil
import subprocess
from time import monotonic

from PySide6.QtCore import QBuffer,QIODevice,Qt
from PySide6.QtGui import QImage


def region(question):
    q = question.casefold().replace('ё','е')
    axes = []
    for low,high in [(r'слева|лев(?:ом|ый|ой|ую|ая)',r'справа|прав(?:ом|ый|ой|ую|ая)'),
                     (r'сверху|вверху|верхн\w*|наверху',r'снизу|внизу|нижн\w*')]:
        a,b = (bool(re.search(r'\b(?:'+part+r')\b',q)) for part in (low,high))
        axes.append(int(b)-int(a))
    if not any(axes) and re.search(r'\b(?:по центру|в центре|посередине)\b',q):
        return (2,2)
    return tuple(axes)


def visual_request(question):
    from .desk_query import parse
    spec = parse(question)
    if spec.metadata or spec.blocked:
        return False
    if spec.visual:
        return True
    q = question.casefold().replace('ё','е').strip()
    if re.search(r'\b(?:не смотри|не используй экран|без экрана|создай|изменить|удали|запиши|переименуй|перемести|открой)\b',q):
        return False
    if re.fullmatch(r'(?:покажи|расскажи|скажи|опиши|посмотри),? (?:мне )?(?:что|какой текст) .*?(?:экран[ае]?|мониторе|окне)',q):
        return True
    if re.fullmatch(r'(?:какую вкладку я открыл[а]?|где находится (?:нужная )?кнопка на экране|что изменилось после последнего действия|какой элемент интерфейса нужно нажать)',q):
        return True
    target = re.search(r'\b(?:на (?:моем )?(?:экране|мониторе)|в (?:этом |активном )?окне|с экрана|экрана)\b',q)
    desktop = re.search(r'\b(?:стол[ае]?|рабочем столе|знач\w+|иконк\w*)\b',q)
    visible = re.search(r'\b(?:видишь|видно|видны|виден|видна|видимые|отобража\w*|значок|иконк\w*)\b',q)
    return bool((target or desktop and (visible or any(region(q)))) and
                re.match(r'^(?:(?:луна|пожалуйста|а|скажи),? )*(?:что|кто|какая|како\w*|каки\w*|где|сколько|как называ\w+|назови|найди|покажи|прочитай|опиши|посмотри|объясни|сравни|распознай|перепиши|видишь)\b',q))


def follow_region(question,history):
    if not history or history[-1][0]!='assistant' or len(history[-1])<3:
        return False
    source = history[-1][2] or ''
    if not source.startswith(('Источник · Снимок экрана','Источник · Рабочий стол · ')):
        return False
    q=question.casefold().strip(' ?!.')
    if re.fullmatch(r'(?:а )?что (?:там|здесь|тут) написано',q):
        return True
    return bool(any(region(q)) and re.fullmatch(
        r'(?:(?:а|теперь|что|там|видно|написано|прочитай|посмотри|в|на|по|справа|слева|снизу|сверху|внизу|вверху|центре|центру|посередине|верхнем|нижнем|левом|правом|углу)\s*)+',q))


def crop(frame,axes):
    from .capture import decoded
    image=decoded(frame)
    if image.isNull():
        raise ValueError('Кадр повреждён. Повтори запрос.')
    def bounds(size,side):
        if side==2:
            return size//5,4*size//5
        if side<0:
            return 0,(size+1)//2
        if side>0:
            return size//2,size
        return 0,size
    x,r=bounds(image.width(),axes[0])
    y,b=bounds(image.height(),axes[1])
    return image.copy(x,y,r-x,b-y) if any(axes) else image


def png(image):
    buf=QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf,'PNG'):
        raise ValueError('Не удалось подготовить область экрана.')
    return bytes(buf.data())


def wants_text(question):
    q=question.casefold()
    return bool(re.search(r'\b(?:прочитай|распознай|перепиши|написано|надпись|текст|номер|цифры)\b',q)
                and not re.search(r'объясни|почему|переведи|сравни|перескажи|что значит|ошибк|значок|файл|иконк',q))


@span('screen_ocr')
def read_text(image,question,cancelled):
    """Return confident, bounded lines only. No temporary files, no shell."""
    exe=shutil.which('tesseract')
    if not exe:
        return ''
    if image.width()*image.height()<=1200000:
        image=image.scaledToWidth(min(2400,image.width()*2),Qt.SmoothTransformation)
    gray=image.convertToFormat(QImage.Format_Grayscale8)
    sample=gray.scaled(24,24,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
    if sum(bytes(sample.constBits()))<128*sample.sizeInBytes():
        gray.invertPixels()
    payload=png(gray)
    args=[exe,'stdin','stdout','-l','rus+eng','--psm','11','tsv']
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          env={**os.environ,'OMP_THREAD_LIMIT':'2'}) as job:
        limit=monotonic()+7
        try:
            while True:
                if cancelled():
                    raise InterruptedError
                if monotonic()>limit:
                    return ''
                try:
                    out,_=job.communicate(payload,timeout=.15)
                    break
                except subprocess.TimeoutExpired:
                    payload=None
        finally:
            if job.poll() is None:
                job.kill()
                job.wait()
    if job.returncode:
        return ''
    lines={}
    digits=[]
    for row in csv.DictReader(io.StringIO(out.decode('utf-8','replace')),delimiter='\t',quoting=csv.QUOTE_NONE):
        word=(row.get('text') or '').strip()
        if not word:
            continue
        try:
            confidence=float(row['conf'])
            key=tuple(row[k] for k in ('block_num','par_num','line_num'))
        except (TypeError,KeyError,ValueError):
            continue
        lines.setdefault(key,[]).append((word,confidence))
        if confidence>=82 and re.fullmatch(r'\d{3,16}',word):
            digits.append(word)
    if re.search(r'\b(?:номер|цифры|код)\b',question,re.I):
        return digits[0] if len(digits)==1 and len(lines)<=3 else ''
    if not 1<=len(lines)<=6:
        return ''
    words=[(word,c) for line in lines.values() for word,c in line]
    if min(c for _,c in words)<60 or sum(c for _,c in words)<82*len(words):
        return ''
    result='\n'.join(' '.join(word for word,_ in line) for line in lines.values())
    return result if len(result)<=500 and re.search(r'\w',result) else ''


def covered_desktop(engine,question,axes):
    """Reject guesses about desktop icons behind the foreground window."""
    q=question.casefold()
    if not re.search(r'\b(?:на (?:рабочем )?столе|рабочего стола)\b',q):
        return ''
    if engine.screen.source!=1:
        return 'Вижу только выбранное окно. Для значков рабочего стола выбери монитор в KDE.'
    if not engine.desktop or not engine.screen.geometry:
        return ''
    try:
        windows=engine.desktop.windows
        active=windows.active(windows.list())
    except (ValueError,OSError):
        return ''
    if not active or not active.get('rect') or active.get('minimized'):
        return ''
    x,y,w,h=engine.screen.geometry
    left,top,width,height=active['rect']
    if w<=0 or h<=0:
        return ''
    # Compare in logical coordinates of the selected monitor, including offsets.
    def segment(start,size,side):
        a,b={-1:(0,.5),1:(.5,1),2:(.2,.8),0:(0,1)}[side]
        return start+a*size,start+b*size
    x0,x1=segment(x,w,axes[0])
    y0,y1=segment(y,h,axes[1])
    dx=max(0,min(x1,left+width)-max(x0,left))
    dy=max(0,min(y1,top+height)-max(y0,top))
    if dx*dy>=.88*(x1-x0)*(y1-y0):
        return ('Окно перекрывает выбранную область. Для обзора без окон скажи «Покажи весь рабочий стол». '
                'Для списка по имени — «Покажи все файлы на рабочем столе».')
    return ''


def local_question(question):
    """The crop is already positioned. Do not ask the model to find the corner twice."""
    text=re.sub(r'\b(?:в |на )?(?:(?:левом|правом|верхнем|нижнем) ){1,2}углу(?: (?:экрана|окна|монитора))?\b',
                '',question,flags=re.I)
    text=re.sub(r'\b(?:слева|справа|сверху|снизу|вверху|внизу|по центру|в центре|посередине)\b',
                '',text,flags=re.I)
    return ' '.join(text.split()).replace(' .','.').replace(' ?','?')


def digit_length(question):
    m=re.search(r'\b(?:только|ровно) (\d{1,2}|четыре|пять|шесть|семь|восемь) цифр',question,re.I)
    if not m:
        return None
    word=m[1].casefold()
    return int(word) if word.isdigit() else {'четыре':4,'пять':5,'шесть':6,'семь':7,'восемь':8}[word]
