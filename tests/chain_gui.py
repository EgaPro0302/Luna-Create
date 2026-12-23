"""Real Qt requests with local 4B. Simulate refusal only at xdg-open handoff."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from luna.ui import Window
from luna.qwen35 import PROFILE

app=QApplication([])
def wait():
    start=monotonic()
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()-start<130
    app.processEvents()

def ask(text):
    w.input.setPlainText(text)
    w.send()
    wait()
    assert w.history[-1][0]=='assistant',w.notice.text()
    answer=w.history[-1][1]
    print(repr(answer),flush=True)
    assert answer.splitlines()[0] in w.view.toPlainText()
    return answer

with TemporaryDirectory() as tmp:
    folder=Path(tmp)
    prefs=QSettings(str(folder/'window.ini'),QSettings.IniFormat)
    prefs.setValue('model',PROFILE)
    prefs.sync()
    root=folder/'Desktop'
    original='Превет, Елена! У нас 42 книги.'
    for name in ('Альфа','Бета'):
        (root/name).mkdir(parents=True)
        (root/name/'Сводка.txt').write_text(original)
    w=Window(folder)
    try:
        w.show()
        wait()
        w.engine.tool_root=str(root)
        w.engine.access.grant(root)
        w.engine.desktop.inventory.root=root
        with patch('luna.cards.QProcess.startDetached',return_value=(False,0)) as launch:
            answer=ask('Найди Сводка.txt, прочитай его, исправь ошибки и сохрани результат')
            assert 'Бета/Сводка.txt' in answer and 'Альфа/Сводка.txt' in answer
            assert ask('Второй из них')=='Бета/Сводка.txt'
            launch.assert_not_called()
            result=ask('Исправь в нём опечатки и сохрани, а затем открой его.')
            assert (root/'Альфа/Сводка.txt').read_text()==original
            assert (root/'Бета/Сводка.txt').read_text()=='Привет, Елена! У нас 42 книги.'
            assert 'не подтверждено' in result and 'записан' in result
            launch.assert_called_once_with('/usr/bin/xdg-open',[str(root/'Бета/Сводка.txt')])
            assert len(w.view.buttons)==1
            w.engine.access.settings().setValue('preset','deny')
            assert 'запрещены' in ask('Открой его.')
            assert launch.call_count==1
        print('chain OK')
    finally:
        w.close()
