"""Fresh Qt profile. Full answers, no prompt or response logging."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from luna.ui import Window
from luna.qwen35 import PROFILE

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
        for i,(query,part) in enumerate([
            ('Какой газ растения поглощают при фотосинтезе?','углекисл'),
            ('Назови столицу Италии.','рим'),
            ('Какая планета ближе всего к Солнцу?','меркур'),
            ('Кто написал роман «Война и мир»?','толсто'),
            ('Назови самый большой океан Земли.','тихи'),
            ('Объясни подробно, как работает двигатель.',''),
            ('Назови столицу Франции.','париж')]):
            w.input.setPlainText(query)
            w.send()
            trace=w.job.trace
            pid=w.engine.process.pid
            pump(i==5)
            response=w.history[-1][1]
            print(json.dumps(dict(case=i,first=trace.ttft,paint=trace.first_paint,final=trace.last_paint,
                calls=trace.calls,length=len(response),cancelled=trace.cancel_at is not None,
                reused=pid==w.engine.process.pid,match=part in response.lower() if part else None,
                measured=trace.inference)),flush=True)
            assert w.engine.model==PROFILE
    finally:
        w.close()
