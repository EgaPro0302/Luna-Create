"""Explicit KDE consent. Compare only solid colour markers in memory."""
from tempfile import TemporaryDirectory
from pathlib import Path
from time import monotonic
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.windows import WindowManager

app = QApplication([])
assert app.platformName()=='wayland'
wm = WindowManager()
windows = []
for i,color in enumerate(['#2853ab','#a13032']):
    w = QLabel('    Luna · Проверка монитора KDE')
    w.setWindowTitle('Luna Portal '+str(i))
    w.setStyleSheet('background:'+color+';color:white;font-size:24px')
    windows.append(w)
windows[0].showMaximized()
QTest.qWait(400)
with TemporaryDirectory() as tmp:
    access = Access(Path(tmp))
    prefs = access.settings()
    prefs.setValue('source',1)
    prefs.setValue('screen',False)
    prefs.sync()
    m = ScreenCaptureManager(access)
    try:
        m.start()
        deadline=monotonic()+110
        while not m.frames and not m.error and monotonic()<deadline:
            QTest.qWait(100)
        assert m.frames and m.source==1,'Monitor not selected'
        print('monitor active',flush=True)
        for i in (0,1,0):
            if i==0:
                windows[1].hide()
            windows[i].showMaximized()
            windows[i].activateWindow()
            QTest.qWait(650)
            after=monotonic()
            for _ in range(50):
                QTest.qWait(100)
                with m.condition:
                    if not m.frames or m.frames[-1][0]<=after:
                        continue
                    image=QImage.fromData(m.frames[-1][1])
                if image.isNull():
                    continue
                pixel=image.pixelColor(image.width()//2,image.height()//2)
                if (pixel.red()-pixel.blue())*(1 if i else -1)>50:
                    break
            else:
                raise AssertionError('No fresh colour marker')
            active = wm.active(wm.list())
            print('fresh marker',i,'focus',bool(active and active['title'].startswith('Luna Portal '+str(i))),flush=True)
            assert active and active['title'].startswith('Luna Portal '+str(i))
    finally:
        m.stop(revoke=True,shutdown=True)
        wm.close()
        for window in windows:
            window.close()
        assert not m.frames and not prefs.contains('restore') and m.source==0
        print('stopped and cleared')
