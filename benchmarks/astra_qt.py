"""Measure offscreen Qt rendering, using installed models and a disposable profile."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from unittest.mock import Mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from luna.config import available_models,public_name
from luna.ui import Window

app = QApplication([])
assert app.platformName()=='offscreen'
app.setQuitOnLastWindowClosed(False)
countries = 'Франции Италии Германии Испании Португалии Бельгии Польши Австрии Японии Канады Венгрии Чехии Норвегии Швеции Дании Финляндии Греции Китая Индии Турции'.split()
capitals = 'Париж Рим Берлин Мадрид Лиссабон Брюссель Варшава Вена Токио Оттава Будапешт Прага Осло Стокгольм Копенгаген Хельсинки Афины Пекин Дели Анкара'.split()


def pump():
    end = perf_counter()+150
    while w.job:
        app.processEvents()
        sleep(.002)
        assert perf_counter()<end
    app.processEvents()


from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from unittest.mock import patch
for model in available_models():
 with TemporaryDirectory() as tmp:
    root = Path(tmp)
    settings = QSettings(str(root/'window.ini'),QSettings.IniFormat)
    settings.setValue('model',model)
    settings.setValue('effects/uiAudio',False)
    settings.setValue('output',256)
    settings.sync()
    w = Window(root)
    w.show()
    try:
        pump()
        w.engine.approve=Mock(return_value=False)
        w.engine.screen.start=Mock(side_effect=ValueError('Захват не разрешён на стенде'))
        w.engine.desktop.windows.list=Mock(return_value=[])
        with patch('luna.ui.Job.ask',return_value=False),patch('PySide6.QtCore.QProcess.startDetached',side_effect=AssertionError):
            for q in ['Как тебя зовут?', 'А конкретнее, какая модель?', 'Открой Фаер Фокс и VS Code','Покажи рабочий стол']:
                w.input.setPlainText(q)
                start=perf_counter()
                QTest.keyClick(w.input,Qt.Key_Return)
                pump()
                print(public_name(model),q,round(perf_counter()-start,3),str(w.history[-1])[:145] if w.history else w.notice.text(),flush=True)
    finally:
        w.close()
