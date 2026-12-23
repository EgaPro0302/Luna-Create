"""Run actual vision models on a selected area with conflicting neighbouring content."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtGui import QImage,QPainter
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.engine import Engine
from luna.vision import NAME
from luna.qwen35 import VISION
from luna.screen_detail import png

app=QApplication([])
canvas=QImage(1920,1080,QImage.Format_RGB32)
canvas.fill(Qt.white)
paint=QPainter(canvas)
for i,value in enumerate(['382916','491872','931856','681273']):
    label=QLabel(value)
    label.resize(960,540)
    label.setAlignment(Qt.AlignCenter)
    label.setStyleSheet('background:white;color:black;font-size:48px')
    paint.drawImage(i%2*960,i//2*540,label.grab().toImage())
paint.end()
frame=png(canvas)
with TemporaryDirectory() as tmp:
    e=Engine(Path(tmp))
    e.access=Access(tmp)
    e.approve=lambda *_:False
    e.screen=ScreenCaptureManager(e.access)
    e.screen.source=1
    try:
        for model in (VISION,NAME):
            e.vision_model=model
            out=[]
            with patch.object(e.screen,'collect',return_value=[frame]),patch('luna.screen_detail.shutil.which',return_value=None):
                source=e.answer([],'Прочитай номер в правом верхнем углу экрана. Только шесть цифр.',[],(1,False),out.append,lambda _:None,lambda:False)
            print(source,repr(out),flush=True)
            assert source.endswith(model)
            assert out==['491872']
    finally:
        e.close()
