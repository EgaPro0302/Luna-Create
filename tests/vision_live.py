"""Manual end-to-end test. Requires permission in KDE."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from PySide6.QtWidgets import QApplication
from luna.ui import Window, ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp:
    window = Window(Path(tmp))
    window.show()

    def wait():
        deadline = time.monotonic()+240
        while window.job:
            app.processEvents()
            time.sleep(.01)
            assert time.monotonic()<deadline
        assert not window.notice.text(),window.notice.text()

    try:
        wait()
        for i, question in enumerate(('Что у меня на рабочем столе?', 'Что изменилось?')):
            window.input.setPlainText(question)
            window.send()
            wait()
            role,text,source = window.history[-1]
            assert role=='assistant' and text and 'Qwen3-VL' in source
            if i:
                assert worker is window.engine.screen.worker and pid==window.engine.vision.process.pid
            worker = window.engine.screen.worker
            pid = window.engine.vision.process.pid
            print('Анализ завершён. Длина ответа',len(text))
        window.input.setPlainText('Останови наблюдение')
        window.send()
        wait()
        worker.join(5)
        assert not worker.is_alive()
    finally:
        window.close()
