"""Two independent random numbers per page. Qt offscreen, no screen access."""
import secrets,time
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QRect
from PySide6.QtGui import QImage,QPainter,QFont
from luna.engine import Engine
from luna.vision import NAME,describe,encode
from luna.screen_detail import read_text
from luna.qwen35 import VISION

app=QApplication([])
numbers=secrets.SystemRandom().sample(range(100000,999999),4)
def page(index):
    image=QImage(800,400,QImage.Format_RGB32)
    image.fill('white')
    painter=QPainter(image)
    painter.setFont(QFont('DejaVu Sans',26))
    for row in (0,1):
        rect=QRect(0,row*200,800,200)
        painter.drawText(rect,Qt.AlignCenter,'Код заявки   '+str(numbers[2*index+row]))
    painter.end()
    return image

pages=list(map(page,(0,1)))
cases=[(0,0),(0,1),(1,0),(1,1),(1,1)]
for side in (0,1):
    samples=[]
    correct=0
    for i in range(15):
        frame=pages[i%2].copy(0,side*200,800,200)
        start=time.perf_counter()
        value=read_text(frame,'Код заявки',lambda:False)
        samples.append(round(1000*(time.perf_counter()-start),2))
        correct+=value==str(numbers[(i%2)*2+side])
    print('OCR',side,correct,sorted(samples)[7],max(samples),flush=True)
for model in (NAME,VISION):
    e=Engine(model=model,limit=4096)
    try:
        start=time.monotonic()
        e.start()
        with e.client() as c:
            assert c.get('/props').json()['modalities']['vision']
            print(model,e.process.pid,'start',round(time.monotonic()-start,3),flush=True)
            for index,row in cases:
                prompt='Назови '+('нижний' if row else 'верхний')+' код заявки. Только шесть цифр.'
                start=time.monotonic()
                answer=describe(c,encode(pages[index]),prompt,model=model)
                expected=str(numbers[index*2+row])
                print(model,index,row,round(time.monotonic()-start,3),answer==expected,expected in answer,flush=True)
    finally:
        e.close()
