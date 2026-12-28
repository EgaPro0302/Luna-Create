"""Cold Enter and immediate Enter after Stop, using only the visible UI."""
import json,os,sys,tempfile,time
from pathlib import Path
from time import perf_counter as clock
tmp=tempfile.TemporaryDirectory()
root=Path(tmp.name)
os.environ.update(HOME=str(root),QT_QPA_PLATFORM='wayland',**{'XDG_'+k+'_HOME':str(root/k) for k in ('CONFIG','DATA','CACHE','STATE')})
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings,Qt
from PySide6.QtTest import QTest
from luna.config import profiles,build_id
from luna.ui import Window,ASSETS
app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
idx=int(sys.argv[1])
model=list(profiles())[idx]
prefs=QSettings(str(root/'window.ini'),QSettings.IniFormat)
for key,val in [('model',model),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:prefs.setValue(key,val)
prefs.sync()
boot=clock()
w=Window(root)
w.show()
def enter(q):
    w.input.setPlainText(q)
    t=clock()
    QTest.keyClick(w.input,Qt.Key_Return)
    return t
def pump():
    app.processEvents()
    time.sleep(.005)
def check(label,stamp,expected,ack=None):
    seen=None
    while w.job:
        if w.job.args and not w.job.cancelled:seen=w.job.trace
        pump()
        assert clock()-stamp<120
    QTest.qWait(80)
    assert w.engine.model==model
    print(json.dumps(dict(model=idx,build=build_id(),case=label,ack=ack,accepted=bool(seen),
        elapsed=clock()-stamp,from_boot=clock()-boot,correct=bool(seen and w.history and w.history[-1][1].strip().lower()==expected),
        first=seen.ttft if seen else None,paint=seen.last_paint if seen else None,
        measured=seen.inference if seen else [])),flush=True)
try:
    check('cold',enter('Назови столицу Австрии одним словом.'),'вена')
    for phase in ('input','stream'):
        if w.engine.resources.load.pressure:raise SystemExit('resource pressure')
        w.input.clear()
        QTest.mouseClick(w.new,Qt.LeftButton)
        started=enter('Подробно объясни механизм образования осадков в атмосфере.')
        while w.job and (not w.partial if phase=='stream' else not w.job.trace.inference):
            pump()
            assert clock()-started<120
        assert w.job
        stop=clock()
        QTest.mouseClick(w.go,Qt.LeftButton)
        ack=clock()-stop
        check(phase,enter('Назови столицу Чехии одним словом.'),'прага',ack)
finally:w.close()
