"""Explicit local VL test using an actual Qt error dialog rendered in memory."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox
from luna.engine import Engine
from luna.vision import encode, inspect_screen

app = QApplication([])
box = QMessageBox(QMessageBox.Critical,'Редактор документов',
                  'Ошибка 507. Не удалось сохранить отчёт.\nНа диске недостаточно места.')
box.setStyleSheet('QWidget{font-size:22px;background:#222328;color:white;padding:16px}')
box.show()
app.processEvents()
engine = Engine()
engine.approve = lambda *_:True
try:
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'error.png'
        assert box.grab().save(str(path))
        box.close()
        with patch('luna.vision.capture',lambda _:encode(path)):
            text = inspect_screen(engine,'Какой код ошибки и почему возникла ошибка?',
                                  lambda *_:None,lambda:False)
            print(text)
            assert '507' in text and any(word in text.lower() for word in ('мест','диск','пространств'))
finally:
    engine.close()
