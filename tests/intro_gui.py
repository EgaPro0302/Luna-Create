"""Accelerated, deterministic integration checks for the native startup layer."""
import os,tempfile,time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt,QTimer,QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from luna.ui import ASSETS,Window
from luna.dialogs import Settings
from luna.audio import Voice

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait(until):
    limit=time.monotonic()+8
    while not until():
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic()<limit
    app.processEvents()


with tempfile.TemporaryDirectory() as tmp,patch('luna.engine.Engine.start') as start:
    root=Path(tmp)
    w=Window(root)
    w.sound.player=None
    w.launch()
    w.show()
    wait(lambda:w.job is None)
    a=w.intro
    a.timer.stop()
    a.started=time.monotonic()-1.2
    a.ready=1
    a.tick()
    assert 1.2<=a.t<2.81
    for size in [(900,620),(1180,780),(1366,768),(1920,1080),(2560,1440),(3840,2160)]:
        w.resize(*size)
        a.started=time.monotonic()-1.25
        a.tick()
        assert a.size()==w.size()
        # Explicit rendering also covers dimensions larger than the physical screen.
        frame=a.grab()
        assert not frame.isNull()
        print(app.platformName(),size,frame.devicePixelRatio(),frame.size(),flush=True)
    w.resize(1180,780)
    w.showMinimized()
    app.processEvents()
    w.showNormal()
    a.started=time.monotonic()-7
    a.tick()
    assert not w.intro and not a.timer.isActive()
    if not os.getenv('LUNA_USE_QUICK'):
        from luna.visuals import Starfield
        assert isinstance(w.moon,Starfield)
        w.resize(1226,832)
        app.processEvents()
        assert w.moon.isVisible()
        origin=w.moon.mapTo(w,QPoint())
        for _ in range(3):
            w.moon.tick()
            image=w.grab().toImage()
            dpr=image.devicePixelRatio()
            for dy in (0,w.moon.height()):
                x=round((origin.x()+w.moon.width()/2)*dpr)
                y=round((origin.y()+dy)*dpr)
                colors=[image.pixelColor(x,y+k) for k in (-1,0)]
                assert all(c.alpha()==255 for c in colors)
                assert abs(colors[0].blue()-colors[1].blue())<5,colors
    w.input.setPlainText('Черновик')
    with w.db:
        w.db.execute("INSERT INTO messages VALUES(NULL,?,'user','Сохранено','')",(w.chat,))
    w.reload(w.chat)
    def change():
        options=app.activeModalWidget()
        assert isinstance(options,Settings)
        options.inputs['launchVolume'].setValue(17)
        options.inputs['launchAudio'].setChecked(False)
        options.inputs['quality'].setCurrentIndex(2)
        options.accept()
    QTimer.singleShot(20,change)
    w.options()
    w.launch(w.effects)
    QTest.keyClick(w.intro,Qt.Key_Escape)
    assert w.intro is None and start.call_count==1
    w.close()
    w=Window(root)
    w.launch()
    w.show()
    wait(lambda:w.job is None)
    assert w.history[0][1]=='Сохранено'
    assert w.input.toPlainText()=='Черновик'
    assert w.effects['launchVolume']==17 and w.effects['quality']==2
    w.intro.started=time.monotonic()-6.5
    w.intro.ready=1
    w.intro.tick()
    w.grab()
    w.close()
    assert not w.intro
    start.side_effect=ValueError('Модель недоступна')
    w=Window(root)
    w.launch()
    w.show()
    wait(lambda:w.job is None)
    assert 'недоступна' in w.notice.text()
    w.intro.started=time.monotonic()-8
    w.intro.ready=1
    w.intro.tick()
    assert not w.intro
    w.close()

with tempfile.TemporaryDirectory() as tmp:
    def slow(engine,cancelled):
        deadline=time.monotonic()+3
        while not cancelled() and time.monotonic()<deadline:
            time.sleep(.01)
    with patch('luna.engine.Engine.start',slow):
        w=Window(Path(tmp))
        w.sound.player=None
        w.launch()
        w.show()
        w.intro.started=time.monotonic()-14
        w.intro.tick()
        assert w.intro is None  # Never block on model readiness
        assert w.job and not w.job.isInterruptionRequested()
        w.launch(w.effects)
        w.close()
        wait(lambda:not w.job)
        assert not w.intro and not w.sound.findChildren(Voice)
print('Intro and recovery OK')
