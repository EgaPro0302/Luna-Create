"""Fresh Qt profile. Full answers, no prompt or response logging."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from luna.ui import Window
from luna.qwen35 import PROFILE

from benchmarks.tasks24 import OWNER
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
app=QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    settings=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    settings.setValue('model',PROFILE)
    settings.setValue('effects/uiAudio',False)
    settings.sync()
    w=Window(root)
    w.show()
    def pump(cancel=False):
        start=perf_counter()
        while w.job or w.intro:
            app.processEvents()
            if cancel and w.partial and w.job:
                w.action()
                cancel=False
            sleep(.003)
            assert perf_counter()-start<180
        for _ in range(10):
            app.processEvents()
            sleep(.01)
    try:
        pump()
        for i,(query,part) in enumerate([(q,'кап') for q in OWNER[:2]]+[(OWNER[0],'кап'),('Объясни это проще','кап')]):
            w.input.setPlainText(query)
            QTest.keyClick(w.input,Qt.Key_Return)
            trace=w.job.trace
            pid=w.engine.process.pid
            pump(i==5)
            response=w.history[-1][1]
            print(json.dumps(dict(case=i,first=trace.ttft,paint=trace.first_paint,final=trace.last_paint,
                calls=trace.calls,length=len(response),cancelled=trace.cancel_at is not None,
                reused=pid==w.engine.process.pid,match=part in response.lower() if part else None,
                rate=trace.tokens/trace.generation if trace.generation else None,intervals=trace.intervals,queued=trace.queued,measured=trace.inference,repeat=len(response.split())-len(set(response.split())),logic="проверка логики" in response.lower())),flush=True)
            assert w.engine.model==PROFILE
    finally:
        w.close()
