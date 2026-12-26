"""GUI event assertions with isolated permission state, no system input or audio."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread,Event
from time import monotonic
from unittest.mock import Mock,patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window,ASSETS
from luna.capture import Frame

app = QApplication([])
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w = Window(Path(tmp))
    w.sound.play = Mock()
    w.effects['uiAudio'] = True
    w.show()
    QTest.qWait(120)
    try:
        m = w.engine.screen
        w.input.setFocus()
        assert not w.sound.play.called
        QTest.mouseClick(w.input.viewport(),Qt.LeftButton)
        m.access.settings().setValue('preset','deny')
        w.stop_screen.click()
        assert 'запрещён' in w.notice.text()
        m.access.settings().setValue('preset','custom')
        m.state = 'Ожидание разрешения'
        w.kit.update_screen()
        w.stop_screen.click()
        m.stop_event = Event()
        m.source = 1
        m.state = 'Активно'
        frame = Frame(b'',1,monotonic()-9,1,(4,4),m.stop_event)
        m.frames.append((frame.sampled,frame))
        w.kit.update_screen()
        assert 'Кадру' in w.kit.status.text()
        frame.sampled = monotonic()
        for _ in range(3):
            w.kit.update_screen()
        block = Event()
        m.worker = Thread(target=lambda:block.wait(1))
        m.worker.start()
        w.stop_screen.click()
        assert w.kit.status.text()=='Останавливаем…'
        block.set()
        m.worker.join()
        w.kit.update_screen()
        w.kit.update_screen()
        actual = [call.args[0] for call in w.sound.play.call_args_list]
        assert actual==['focus','share-press','stop-press','share-ready','stop-press','share-ended'],actual
        print(actual)
    finally:
        w.close()
