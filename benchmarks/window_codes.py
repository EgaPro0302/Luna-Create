"""Choose ONLY this synthetic window in the KDE portal. Do not retain frames."""
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtCore import Qt
from luna.access import Access
from luna.capture import ScreenCaptureManager,Frame,decoded
from luna.screen_detail import read_text

app = QApplication([])
window = QLabel()
window.setWindowTitle('Luna · Проверка отдельного окна')
window.resize(640,360)
window.setAlignment(Qt.AlignCenter)
window.show()
codes = secrets.SystemRandom().sample(range(100000,1000000),4)


def show(index):
    window.setStyleSheet('background:white;color:'+('navy' if index%2 else 'black')+';font: bold 50px "DejaVu Sans"')
    window.setText(str(codes[index]))
    app.processEvents()


with TemporaryDirectory() as tmp:
    access = Access(Path(tmp))
    access.settings().setValue('source',2)
    access.settings().setValue('screen',False)
    manager = ScreenCaptureManager(access)
    try:
        show(0)
        manager.start(choose=True)
        for turn,index in enumerate([0,1,0,2,3,1]):
            show(index)
            start = monotonic()
            deadline = start+(95 if not turn else 10)
            manager.signal(b'!')
            while monotonic()<deadline:
                app.processEvents()
                if manager.error:
                    raise RuntimeError(manager.error)
                if manager.frames and manager.frames[-1][0]>start+.1:
                    frame = manager.frames[-1][1]
                    assert manager.source==2 and isinstance(frame,Frame) and frame.fresh
                    value = read_text(decoded(frame),'Код',lambda:False)
                    if value==str(codes[index]):
                        print('confirmed',turn,frame.seq,frame.resolution,flush=True)
                        break
                manager.signal(b'!')
                sleep(.08)
            else:
                raise TimeoutError('Нет подтверждения кода')
            if turn==4:
                pause = monotonic()+30
                while monotonic()<pause:
                    app.processEvents()
                    sleep(.05)
    finally:
        manager.stop(revoke=True,shutdown=True)
        window.close()
        assert not manager.worker.is_alive()
