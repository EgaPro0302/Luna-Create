"""Synthetic textbook, no private attachments or screen capture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from PySide6.QtGui import QImage,QPainter,QFont,QTransform,QGuiApplication
from luna.engine import Engine

app = QGuiApplication([])
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    engine = Engine(root)
    image = QImage(800,350,QImage.Format_RGB32)
    image.fill('white')
    painter = QPainter(image)
    painter.setFont(QFont('DejaVu Sans',32))
    painter.drawText(70,100,'5)  18 + 24 =')
    painter.drawText(70,235,'6)  73 + 19 =')
    painter.end()
    try:
        for angle in (0,90,None):
            start = perf_counter()
            if angle is None:
                painter = QPainter(image)
                painter.fillRect(190,180,90,65,'white')
                painter.end()
            path = root/'page.png'
            image.transformed(QTransform().rotate(angle or 0)).save(str(path))
            out = []
            source = engine.answer([],'Реши только шестую',[str(path)],(1,False),out.append,print,lambda:False)
            print(angle,source,out,round(perf_counter()-start,2),flush=True)
            if angle is None:
                assert '92' not in out[0]
            else:
                assert out[0].endswith(' = 92')
    finally:
        engine.close()
