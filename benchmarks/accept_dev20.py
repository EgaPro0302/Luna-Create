"""Full Qt submission and repeatable fixtures. Never open a personal folder."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from unittest.mock import patch
import sys
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app = QApplication([])
assert app.platformName()=='offscreen'
app.setQuitOnLastWindowClosed(False)
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start',side_effect=AssertionError('unexpected model')):
    root = Path(tmp)
    desk = root/'Рабочий стол'
    desk.mkdir()
    (desk/'Project 90 Day').mkdir()
    for i in reversed(range(1,41)):
        (desk/f'file{i}.txt').touch()
    with patch('luna.engine.Engine.start'):
        window = Window(root)
        window.show()
        def wait():
            deadline = perf_counter()+35
            while window.job:
                app.processEvents()
                sleep(.003)
                assert perf_counter()<deadline
            app.processEvents()
        wait()
    e = window.engine
    e.tool_root = str(desk)
    e.access.grant(desk,['list','read'])
    e.desktop.inventory.root = desk
    def ask(q,expected):
        window.input.setPlainText(q)
        start = perf_counter()
        window.send()
        wait()
        elapsed = round(1000*(perf_counter()-start),1)
        role,answer,source = window.history[-1]
        print(elapsed,source,answer[:120],flush=True)
        assert role=='assistant' and expected in answer and expected in window.view.toPlainText(),q
        assert window.view.horizontalScrollBar().maximum()==0
        return elapsed
    try:
        ask('Какие есть файлы на моем рабочем столе?', 'Показаны 5 из 40')
        ask('Назови седьмой файл на моем рабочем столе','file7.txt')
        ask('А разве там не папка project 90day?', 'Уточни точное имя')
        ask('А разве там не папка Project 90 Day?', 'Project 90 Day — папка')
        ask('Сколько будет 2 в 437 степени?',str(1<<437))
        if '--public' in sys.argv:
            ask('Поищи в интернете, что происходило в СССР в 1937 году','https://ru.wikipedia.org/')
            ask('А что тогда было в образовании?','https://ru.wikipedia.org/')
            ask('Найди последнюю стабильную версию Firefox','https://product-details.mozilla.org/')
            ask('Прочитай https://example.org/','https://example.org/')
        e.access.settings().setValue('internet','off')
        with patch('socket.getaddrinfo',side_effect=AssertionError('unexpected network')):
            ask('Загугли историю', 'нет доступа')
            ask('Сколько будет 1/3+1/6?', '1/2')
            for n in range(20):
                ask(f'Сколько будет 2 в {420+n} степени?',str(1<<(420+n)))
                ask('Сколько файлов на рабочем столе?', '40')
        print('GUI acceptance OK')
    finally:
        window.close()
