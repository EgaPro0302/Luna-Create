"""Simulate slow boot only, exercise real Qt input, task routing and history."""
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Event
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from luna.ui import Window
from time import monotonic

app=QApplication([])
assert app.platformName()=='offscreen'
for mode in ('once','cancel','edit','revoke','policy'):
    gate=Event()
    with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start',side_effect=lambda *a:gate.wait(8)):
        w=Window(Path(tmp))
        try:
            w.show()
            if w.intro:w.intro.finish(True)
            q='Как открыть Firefox?'
            w.input.setPlainText(q)
            for _ in range(2):QTest.keyClick(w.input,Qt.Key_Return)
            assert w.pending_enter
            if mode=='cancel':w.action()
            if mode=='edit':w.input.setPlainText('Открой Firefox')
            if mode=='revoke':w.engine.access.revoke()
            if mode=='policy':w.engine.access.settings().setValue('control',True)
            gate.set()
            t=monotonic()
            while w.job:
                app.processEvents()
                assert monotonic()-t<10
            assert len(w.history)==(2 if mode=='once' else 0),(mode,w.notice.text(),len(w.history))
            print(mode,'OK')
        finally:
            gate.set()
            while w.job:app.processEvents()
            w.close()
