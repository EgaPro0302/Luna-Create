"""Render an isolated Qt widget, never access the desktop or a capture session."""
import json
import sys
from time import monotonic
from PySide6.QtCore import Qt,QBuffer,QIODevice
from PySide6.QtWidgets import QApplication,QLabel
from luna.engine import Engine
from luna.vision import describe,encode,NAME,verify
from luna.qwen35 import VISION

app = QApplication([])
model = VISION if '--four' in sys.argv else NAME
if model==NAME:
    verify(lambda:False)
e = Engine(model=model,limit=4096)
try:
    e.start()
    with e.client() as c:
        assert c.get('/props').json()['modalities']['vision']
        for size,code in [(46,'482791'),(20,'651923'),(13,'297314')]:
            widget = QLabel('Код заявки   '+code)
            widget.setAlignment(Qt.AlignCenter)
            widget.resize(720,300)
            widget.setStyleSheet(f'background:white;color:black;font-size:{size}px')
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            assert widget.grab().save(buf,'PNG')
            image = encode(bytes(buf.data()))
            start = monotonic()
            answer = describe(c,image,'Назови код заявки. Только шесть цифр.',model=model)
            print(json.dumps(dict(size=size,model=model,seconds=round(monotonic()-start,2),match=code in answer,
                                  exact=code==answer)),flush=True)
finally:
    e.close()
