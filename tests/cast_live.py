"""Real KDE test. Select the changing test window or its monitor."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel
from luna.access import Access
from luna.capture import ScreenCaptureManager

app = QApplication([])
window = QLabel()
window.setWindowTitle('Luna · Проверка PipeWire')
window.resize(640, 360)
window.show()
timer = QTimer()
timer.timeout.connect(lambda: window.setText(f'   Luna   {monotonic():.2f}'))
timer.start(100)
done = []


def exercise():
    with TemporaryDirectory() as tmp:
        access = Access(Path(tmp))
        manager = ScreenCaptureManager(access)
        try:
            last = None
            for i in range(5):
                start = monotonic()
                frame, = manager.collect(1, lambda: False)
                print(i+1, round(monotonic()-start, 3), QImage.fromData(frame).size(), flush=True)
                assert frame != last and not QImage.fromData(frame).isNull()
                if i:
                    assert worker is manager.worker
                worker, last = manager.worker, frame
            token = access.settings().value('restore', '')
            print('Persistence', bool(token), flush=True)
            manager.stop()
            worker.join(5)
            assert not worker.is_alive() and not manager.frames
            for restart in (False, True):
                if restart:
                    manager.stop(shutdown=True)
                    manager = ScreenCaptureManager(access)
                frames = manager.collect(2, lambda: False)
                assert frames[0] != frames[1]
                new = access.settings().value('restore', '')
                print('New manager', restart, 'persistent', bool(new), 'rotated', bool(new and new != token), flush=True)
                token = new
                manager.stop(revoke=restart)
            assert not access.settings().contains('restore')
            done.append(True)
        finally:
            manager.stop(shutdown=True)
            if not done:
                done.append(False)


thread = Thread(target=exercise)
thread.start()
poll = QTimer()
poll.timeout.connect(lambda: app.quit() if done else None)
poll.start(50)
app.exec()
thread.join()
assert done[0]
