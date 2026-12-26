"""Only the explicit test window. No frame or recognized text is saved."""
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
codes = secrets.SystemRandom().sample(range(100000,1000000),5)
marker = QLabel(window)
marker.resize(60,60)
marker.show()
colors = ['navy','darkgreen','purple','darkred','blue']


def show(index):
    window.setStyleSheet('background:white;color:black;font: bold 50px "DejaVu Sans Mono"')
    window.setText(str(codes[index]))
    marker.setStyleSheet('background:'+colors[index])
    marker.move(15+index*110,20)
    app.processEvents()


with TemporaryDirectory() as tmp:
    access = Access(Path(tmp))
    access.settings().setValue('source',2)
    access.settings().setValue('screen',False)
    manager = ScreenCaptureManager(access)
    try:
        show(0)
        manager.start(choose=True)
        for turn,index in enumerate([0,1,0,2,3,4,1]):
            start = monotonic()
            manager.signal(b'!')
            show(index)
            deadline = start+(95 if not turn else 7)
            seen = set()
            while monotonic()<deadline:
                app.processEvents()
                if manager.error:
                    raise RuntimeError(manager.error)
                if manager.frames and manager.frames[-1][0]>start:
                    frame = manager.frames[-1][1]
                    assert manager.source==2 and isinstance(frame,Frame) and frame.fresh
                    if frame.seq not in seen:
                        seen.add(frame.seq)
                        page = decoded(frame)
                        area = page.copy(0,page.height()//3,page.width(),page.height()//3)
                        value = read_text(area,'Код',lambda:False)
                        correct = value==str(codes[index])
                        print('turn',turn,'seq',frame.seq,'size',frame.resolution,'OCR',bool(value),'match',correct,flush=True)
                        if correct:
                            break
                manager.signal(b'!')
                sleep(.1)
            else:
                raise TimeoutError(f"Шаг {turn}, новых кадров {len(seen)}, код не подтверждён")
            if turn==5:
                pause = monotonic()+30
                while monotonic()<pause:
                    app.processEvents()
                    sleep(.05)
    finally:
        manager.stop(revoke=True,shutdown=True)
        window.close()
        assert not manager.worker.is_alive()
