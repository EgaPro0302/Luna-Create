"""Manual end-to-end test. An explicit confirmation and the KDE portal are required."""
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
        window.input.setPlainText('Посмотри на экран и объясни, что произошло')
        window.send()
        wait()
        role,text,source = window.history[-1]
        assert role=='assistant' and text and 'Qwen3-VL' in source
        print('Снимок проанализирован. Длина ответа',len(text))
    finally:
        window.close()
