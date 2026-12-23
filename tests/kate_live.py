"""Explicit manual Wayland test. Leaves the synthetic document available for inspection."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from luna.ui import Window

app = QApplication([])
assert app.platformName()=='wayland'
root = Path(sys.argv[1]).resolve()
root.mkdir()
name = 'Luna-'+root.name+'.txt'
with TemporaryDirectory() as tmp:
    w = Window(Path(tmp))
    w.show()
    try:
        def wait():
            for _ in range(1600):
                QTest.qWait(50)
                if not w.job:
                    return
            raise TimeoutError
        wait()
        w.engine.access.grant(root)
        w.engine.tool_root = str(root)
        w.input.setPlainText(f'Создай файл {name} и запиши туда «ГОТОВО\nПроверено»')
        w.send()
        wait()
        QTest.qWait(350)
        assert (root/name).read_bytes()=='ГОТОВО\nПроверено'.encode()
        assert not any(name in item['title'] for item in w.engine.desktop.windows.list())
        button = w.view.buttons[0][1]
        QTest.mouseClick(button,Qt.LeftButton)
        print(w.notice.text(),flush=True)
        for _ in range(30):
            QTest.qWait(300)
            if any(name in item['title'] and 'kate' in item['app'].lower() for item in w.engine.desktop.windows.list()):
                print('KWin confirmed Kate title')
                break
        else:
            raise AssertionError('No matching Kate window')
    finally:
        w.close()
