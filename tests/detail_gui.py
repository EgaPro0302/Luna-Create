"""Two regions, fresh frame and local OCR. Optional live Portal test on our own window."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QLabel,QWidget,QGridLayout
from PySide6.QtGui import QImage
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.desktop import DesktopAgent
from luna.engine import Engine
from luna.qwen35 import VISION
from luna.screen_detail import png

live='--portal' in sys.argv
app=QApplication([])
panel=QWidget()
panel.setWindowTitle('Luna · Два номера')
panel.setStyleSheet('background:#192533;color:white')
panel.resize(1440,810)
grid=QGridLayout(panel)
labels=[]
for i,num in enumerate(('735261','482791','614928','349817')):
    label=QLabel('Билет   '+num)
    label.setStyleSheet('font-size:18px')
    grid.addWidget(label,i//2,i%2,Qt.AlignCenter)
    labels.append(label)
panel.show()
QTest.qWait(180)
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    e=Engine(root)
    e.access=Access(root)
    e.vision_model=VISION
    e.approve=lambda *_:False
    e.desktop=DesktopAgent(e)
    e.screen=m=ScreenCaptureManager(e.access)
    history=[]
    def check(q,expected):
        out=[]
        start=monotonic()
        source=e.answer(history,q,[],(1,False),out.append,lambda _:None,lambda:False)
        answer=''.join(out).splitlines()[-1]
        print(q,source,answer==expected,round(monotonic()-start,2),flush=True)
        assert answer==expected and source.endswith('OCR')
        history.extend([('user',q,''),('assistant',answer,'Источник · '+source)])
    try:
        if live:
            assert app.platformName()=='wayland'
            prefs=e.access.settings()
            prefs.setValue('source',2)
            prefs.setValue('screen',False)
            prefs.sync()
            m.start()
            limit=monotonic()+100
            while not m.frames and not m.error and monotonic()<limit:
                QTest.qWait(80)
            assert m.frames and m.source==2,'Select the test window'
            size=QImage.fromData(m.frames[-1][1]).size()
            print('Portal',size.width(),size.height(),flush=True)
        else:
            m.source=2
            m.collect=lambda *_:[png(panel.grab().toImage())]
        with patch('luna.vision.VisionEngine.respond',side_effect=AssertionError('OCR fallback')),patch.object(
                e.desktop.inventory,'list',side_effect=AssertionError('unexpected inventory')):
            check('Прочитай номер в левом верхнем углу экрана','735261')
            check('А что написано справа внизу?', 'Билет 349817')
            labels[3].setText('Билет   372518')
            QTest.qWait(750)
            check('Прочитай номер справа внизу на экране','372518')
    finally:
        m.stop(revoke=True,shutdown=True)
        e.close()
        assert not m.frames
        panel.close()
