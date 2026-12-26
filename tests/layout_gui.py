"""Exercise compact and wide layouts without opening personal data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())


def settle():
    end = monotonic()+.4
    while monotonic()<end:
        app.processEvents()
        sleep(.01)


with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w = Window(Path(tmp))
    w.show()
    try:
        for width,height in [(1440,900),(1180,780),(900,620)]:
            w.resize(width,height)
            settle()
            if dest:=os.getenv('LUNA_SCREEN_DIR'):
                w.grab().save(f'{dest}/empty{width}.png')
            print(width,w.width(),w.height(),w.minimumSizeHint())
            assert w.width()==width and w.height()==height
            assert not w.add.icon().isNull()
            w.chip.show()
            w.go.setText('Остановить')
            w.state.setText('00:42  ·  Подготовка локальной модели')
            settle()
            assert w.width()==width and w.go.width()>=w.go.sizeHint().width()
            for widget in (w.add,w.chip,w.model_picker,w.vision_picker,w.go):
                assert widget.isVisible() and widget.parentWidget().rect().contains(widget.geometry())
            w.chip.hide()
            w.toggle.click()
            settle()
            assert w.sidebar.isHidden()
            w.toggle.click()
            settle()
            assert w.sidebar.isVisible()
            w.go.setText('Отправить  ↑')
            w.state.setText('Ожидание')
    finally:
        w.close()
