"""Exercise both local vision servers on the same synthetic pixels without Portal."""
from tempfile import TemporaryDirectory
from pathlib import Path
from PySide6.QtCore import Qt,QBuffer,QIODevice
from PySide6.QtWidgets import QApplication,QLabel
from luna.engine import Engine
from luna.vision import VisionEngine,NAME
from luna.qwen35 import VISION
from luna.capture import ScreenCaptureManager
from luna.access import Access

app=QApplication([])
widget=QLabel('Билет   735261')
widget.setAlignment(Qt.AlignCenter)
widget.resize(720,300)
widget.setStyleSheet('background:white;color:black;font-size:54px')
buf=QBuffer()
buf.open(QIODevice.WriteOnly)
assert widget.grab().save(buf,'PNG')
frame=bytes(buf.data())
with TemporaryDirectory() as tmp:
    e=Engine(Path(tmp))
    e.screen=ScreenCaptureManager(Access(tmp))
    agent=VisionEngine(e)
    calls=[]
    previous=None
    try:
        for model in (VISION,NAME):
            e.vision_model=model
            calls.clear()
            for n in range(2):
                answer=agent.analyze(frame,'Назови номер билета. Только шесть цифр.',lambda *_:calls.append(1),lambda:False)
                print(model,'cached' if n else 'generated',repr(answer),flush=True)
                assert len(calls)==1
                assert '735261' in answer
            assert e.vision.model==model
            if previous:
                assert previous.poll() is not None
            previous=e.vision.process
        print('vision switch OK')
    finally:
        e.close()
