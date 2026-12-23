"""Real Qt chat and local inference. Only the system handoff is intercepted by default."""
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window

app = QApplication([])
app.setQuitOnLastWindowClosed(False)


def wait():
    start = time.monotonic()
    while w.job or time.monotonic()-start<.2:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<120


def ask(q):
    w.input.setPlainText(q)
    w.send()
    wait()
    assert w.history[-1][0]=='assistant',w.notice.text()
    result = w.history[-1][1]
    print(repr(result),flush=True)
    return result


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    root = folder/'Desktop'
    root.mkdir()
    (root/'00_Папка').mkdir()
    for name in 'dcba':
        (root/(name+'.txt')).write_text('Елена купила три яблока. Она испекла пирог.' if name=='b' else name)
    from PySide6.QtCore import QSettings
    from luna.config import MODEL
    prefs = QSettings(str(folder/'window.ini'),QSettings.IniFormat)
    prefs.setValue('model',MODEL)
    prefs.sync()
    if '--four' in sys.argv:
        from PySide6.QtCore import QSettings
        from luna.qwen35 import PROFILE
        from luna.config import available_models
        assert PROFILE in available_models()
        prefs = QSettings(str(folder/'window.ini'),QSettings.IniFormat)
        prefs.setValue('model',PROFILE)
        prefs.sync()
    w = Window(folder)
    w.show()
    try:
        wait()
        w.engine.access.grant(root)
        w.engine.tool_root = str(root)
        w.engine.desktop.inventory.root = root
        assert 'a.txt' in ask('Какие файлы у меня на рабочем столе?')
        assert ask('Назови самый первый файл, только название.')=='a.txt'
        assert ask('А теперь первые три, каждый с новой строки.')=='a.txt\nb.txt\nc.txt'
        assert 'a.txt\nb.txt\nc.txt' in w.view.toPlainText()
        summary = ask('Что во втором? Перескажи в двух предложениях. Не открывай в редакторе.')
        assert 'яблок' in summary and 'пирог' in summary
        assert ask('Как называется мой первый файл на столе?')=='a.txt'
        assert ask('Как называется второй файл на раб столе?')=='b.txt'
        assert ask('Как называются два последних файла?')=='c.txt\nd.txt'
        path = root/'стих.txt'
        ask('Создай на рабочем столе файл стих.txt и запиши туда стихотворение из восьми строк о зиме.')
        poem = path.read_text()
        print(repr(poem),flush=True)
        assert len(poem.splitlines())==8 and 'зим' in poem.lower()
        assert len(w.view.buttons)==1 and poem.splitlines()[0] in w.view.toPlainText()
        ask('Замени его содержимое на «ГОТОВО».')
        assert path.read_bytes()=='ГОТОВО'.encode()
        with patch('luna.cards.QProcess.startDetached',return_value=(True,1)) as handler:
            ask('Добавь отдельной строкой «Проверено», но пока не открывай.')
            handler.assert_not_called()
            assert path.read_bytes()=='ГОТОВО\nПроверено'.encode()
            assert len(w.view.buttons)==1 and 'Предыдущая версия' in w.view.toPlainText()
            button = w.view.buttons[0][1]
            assert button.isVisible() and w.view.viewport().rect().contains(button.geometry())
            QTest.mouseClick(button,Qt.LeftButton)
            assert handler.call_count==1 and handler.call_args.args==('/usr/bin/xdg-open',[str(path)])
            ask('Теперь открой его.')
            assert handler.call_count==2 and handler.call_args.args==('/usr/bin/xdg-open',[str(path)])
            handler.return_value = (False,0)
            QTest.mouseClick(w.view.buttons[0][1],Qt.LeftButton)
            assert 'Не удалось' in w.notice.text()
        w.engine.access.settings().setValue('folder',str(root))
        w.close()
        w = Window(folder)
        w.show()
        wait()
        assert len(w.view.buttons)==1
        assert path.read_bytes()=='ГОТОВО\nПроверено'.encode()
        with patch('luna.cards.QProcess.startDetached') as handler:
            path.write_text('изменено')
            QTest.mouseClick(w.view.buttons[0][1],Qt.LeftButton)
            handler.assert_not_called()
            assert not w.view.buttons
        path = root/'Том.txt'
        with path.open('wb') as stream:
            stream.write('Большое начало\n'.encode())
            stream.write(b'v'*1024**2)
        original=path.read_bytes()
        ask('Добавь в Том.txt отдельной строкой «Завершено».')
        assert path.read_bytes()==original+'\nЗавершено'.encode()
        assert len(w.view.buttons)==1 and 'Большое начало' in w.view.toPlainText()
        assert 'v'*1100 not in w.view.toPlainText()
        print('Qt dialogue, click, restart and bounded preview OK')
    finally:
        w.close()
