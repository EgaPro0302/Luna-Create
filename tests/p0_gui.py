"""Exercise the real send/job/history path without user data or external tools."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
import sys
from PySide6.QtWidgets import QApplication
from luna.ui import Window
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'benchmarks'))
from desktop_p0 import FILES, QUESTIONS, populate

app = QApplication([])
app.setQuitOnLastWindowClosed(False)

def wait():
    deadline=monotonic()+15
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()<deadline
    app.processEvents()

with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'),patch('luna.vision.screen_answer',side_effect=AssertionError):
    root=Path(tmp)
    d=root/'Рабочий стол'
    d.mkdir()
    populate(d)
    w=Window(root)
    try:
        w.show()
        wait()
        e=w.engine
        e.tool_root=str(d)
        e.access.grant(d,['list'])
        e.desktop.inventory.root=d
        with patch.object(e,'start',side_effect=AssertionError),patch('luna.file_tools.snapshot',side_effect=AssertionError):
            compact='На рабочем столе 12 файлов — '+', '.join(FILES[:-1])+' и '+FILES[-1]+' (по имени)'
            for reverse in (False,True):
                if reverse:
                    for name in FILES:
                        (d/name).unlink()
                    for name in reversed(FILES):
                        (d/name).touch()
                for q,answer in [
                    ('какие файлы на моем рабочем столе?', compact),
                    ('посмотри на мой рабочий стол и скажи какие там файлы', compact),
                    ('какие файлы ты видишь на рабочем столе?', '\n'.join(FILES)),
                    (QUESTIONS[0],'\n'.join(FILES[i] for i in (1,6,10))),
                    (QUESTIONS[1],'4'),
                    (QUESTIONS[2],FILES[6] if reverse else 'Считать по имени? По расположению значков пока определить не могу.'),
                    (QUESTIONS[3] if reverse else 'По имени',FILES[6]),
                    ('Сколько файлов на рабочем столе','12'),
                    ('Сколько TXT включая подпапки','5'),('Сколько PDF включая подпапки','4'),
                    ('Назови третий файл по имени на рабочем столе',FILES[2]),
                    ('Назови второй PDF по имени',FILES[6]),
                    ('Назови седьмой TXT по имени','Такого номера нет. Всего в списке — 4.')]:
                    w.input.setPlainText(q)
                    w.send()
                    wait()
                    source='Уточнение' if answer.startswith('Считать') else 'Рабочий стол'
                    assert w.history[-1]==('assistant',answer,'Источник · '+source),(q,w.history[-1])
                    assert answer in w.view.toPlainText()
    finally:
        w.close()
print('P0 GUI OK')
