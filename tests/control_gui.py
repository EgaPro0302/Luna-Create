import tempfile,time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from luna.ui import Window, ASSETS
from luna.control import Control
from luna.config import FLASH,available_models

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
def wait():
    start=time.monotonic()
    while w.job or (panel and panel.worker):
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<70
    app.processEvents()

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    w=Window(root)
    w.show()
    panel=None
    try:
        wait()
        assert FLASH in w.state.text()
        for name in available_models():
            panel=Control(w)
            panel.show()
            panel.combo.setCurrentIndex(panel.combo.findData(name))
            assert panel.combo.currentData()==name and 'Qwen' not in panel.combo.currentText()
            panel.verify()
            wait()
            assert panel.result.text()=='Готово',panel.result.text()
            panel.snapshot()
            wait()
            assert 'Копия' in panel.result.text()
            old=w.engine.process
            panel.load()
            wait()
            assert old.poll() is not None and w.engine.model==name and FLASH in w.state.text()
            check=Control(w)
            assert not check.buttons[5].isEnabled()
            check.close()
            print(name,'OK')
        panel=Control(w)
        assert not panel.buttons[5].isEnabled()
        panel.stop()
        w.engine.process.wait(5)
    finally:
        w.close()
        wait()
