"""Offscreen GUI, real models and a disposable file grant."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
import json
from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    files = root/'Desktop'
    files.mkdir()
    w = Window(root)
    w.show()
    w.engine.tool_root = str(files)
    w.engine.access.grant(files)
    def wait(name,q=''):
        start = last = monotonic()
        gaps = []
        first = None
        if q:
            w.input.setPlainText(q)
            w.send()
        while w.job:
            app.processEvents()
            now = monotonic()
            gaps.append(now-last)
            last = now
            if first is None and w.partial:
                first = now-start
            assert now-start<180
            sleep(.005)
        elapsed = monotonic()-start
        assert not w.notice.text(),w.notice.text()
        print(json.dumps(dict(case=name,ms=round(1000*elapsed),first_ms=round(1000*(first or elapsed)),
                              gap_ms=round(1000*max(gaps)),answer=w.history[-1][1][:90] if q else ''),ensure_ascii=False),flush=True)
    try:
        wait('launch')
        wait('chat','Назови столицу Франции одним словом.')
        wait('write','Создай файл demo.txt и запиши туда Hello')
        wait('read','Прочитай demo.txt')
    finally:
        w.close()
