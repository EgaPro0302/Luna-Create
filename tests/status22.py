"""Qt status must follow the structured outcome, even with a nonempty source."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp, patch('luna.engine.Engine.start'):
    w=Window(Path(tmp))
    w.show()
    def wait():
        end=monotonic()+10
        while w.job:
            app.processEvents()
            sleep(.002)
            assert monotonic()<end
    def send(text,status):
        w.input.setPlainText(text)
        QTest.keyClick(w.input,Qt.Key_Return)
        wait()
        print(text,w.usage.text(),w.history[-1][1])
        assert w.usage.text()==status
    try:
        wait()
        send('Какой седьмой файл на моём рабочем столе?', 'Нужно уточнение')
        send('Какой по расположению седьмой файл?', 'Нет координат')
        send('Сколько будет 7+5?', 'Выполнено')
        def generated(*args, **kwargs):
            from luna.metrics import current
            current.get().calls += 1
            w.engine.outcome = 'ok'
            args[4]('Уточни, какой вариант подходит.')
            return 'Диалог'
        with patch.object(w.engine, 'answer', side_effect=generated):
            send('Проверка нейтрального статуса', 'Ответ получен')
        desk=Path(tmp)/'Desktop'
        desk.mkdir()
        for i in range(1,41):
            (desk/f'item{i}.txt').touch()
        w.engine.tool_root=str(desk)
        w.engine.desktop.inventory.root=desk
        w.engine.access.grant(desk,['list'])
        send('Назови файлы на рабочем столе','Выполнено')
        send('Седьмой из них','Нужно уточнение')
        send('Да','Выполнено')
        assert w.history[-1][1]=='item7.txt'
        with patch.object(w.engine,'answer',side_effect=ValueError('Ошибка проверки')):
            send('Проверка', 'Ошибка')
    finally:
        w.close()
