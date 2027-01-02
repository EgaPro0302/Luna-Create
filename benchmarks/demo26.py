"""KWin + AT-SPI against our own transient Qt window. No user windows are modified."""
import os
import sys
import tempfile
import time
import subprocess
from pathlib import Path
from unittest.mock import Mock
from PySide6.QtWidgets import QApplication,QCheckBox,QVBoxLayout,QWidget,QLineEdit
from PySide6.QtCore import QTimer,QSocketNotifier

def show():
    app=QApplication([])
    app.setApplicationName('LunaCheckDemo')
    app.setDesktopFileName('LunaCheckDemo')
    window=QWidget()
    window.setWindowTitle('LunaCheckDemo example')
    layout=QVBoxLayout(window)
    check=QCheckBox('Line numbers')
    layout.addWidget(check)
    layout.addWidget(QCheckBox('Wrap lines'))
    field=QLineEdit()
    field.setEchoMode(QLineEdit.Password)
    field.setText('NOT_FOR_STORAGE')
    field.setAccessibleName('Secret')
    layout.addWidget(field)
    note=QLineEdit()
    note.setAccessibleName('Title')
    layout.addWidget(note)
    def receive():
        cmd=sys.stdin.readline().strip()
        if cmd=='change':
            check.setChecked(True)
        elif cmd=='restore':
            check.setChecked(False)
            layout.removeWidget(check)
            layout.addWidget(check)
        elif cmd=='text':
            print(int(note.text()=='Тестовый  Заголовок' and field.text()=='NOT_FOR_STORAGE'),flush=True)
            return
        elif cmd=='query':
            print(int(check.isChecked()),flush=True)
        else:
            app.quit()
            return
        if cmd!='query':
            print('ready',flush=True)
    notifier=QSocketNotifier(0,QSocketNotifier.Read)
    notifier.activated.connect(receive)
    window.show()
    QTimer.singleShot(30000,app.quit)
    return app.exec()

if __name__=='__main__' and len(sys.argv)>1:
    sys.exit(show())

from luna.engine import Engine
from luna.access import Access
from luna.desktop import DesktopAgent
from luna.windows import WindowManager

def test():
    with tempfile.TemporaryDirectory() as folder,subprocess.Popen(
            [sys.executable,__file__,'show'],env=dict(os.environ,QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1'),
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
        engine=Engine(Path(folder))
        engine.access=Access(engine.folder)
        engine.desktop=DesktopAgent(engine)
        engine.start=Mock(side_effect=AssertionError('unexpected model'))
        wm=engine.desktop.windows
        actual=wm.list
        wm.list=lambda:[i for i in actual() if i['pid']==child.pid]
        engine.approve=lambda *args:len(wm.list())==1 and wm.list()[0]['pid']==child.pid
        def ask(text):
            output=[]
            t=time.monotonic()
            engine.answer([],text,[],(1,False),output.append,Mock(),lambda:False)
            print(text,engine.outcome,round(time.monotonic()-t,3),' '.join(output),flush=True)
            return ''.join(output)
        def control(command):
            print(command,file=child.stdin,flush=True)
            return child.stdout.readline().strip()
        try:
            time.sleep(1.3)
            assert len(wm.list())==1
            target=wm.list()[0]
            assert target['app']=='LunaCheckDemo',target['app']
            assert 'Меняй' in ask('Покажу, как я делаю в LunaCheckDemo')
            assert control('change')=='ready'
            assert 'Line numbers' in ask('Запиши шаг демонстрации')
            ask('Пауза демонстрации')
            ask('Продолжи демонстрацию')
            assert 'Line numbers' in ask('Заверши демонстрацию')
            ask('Сохрани приём Строки')
            assert 'NOT_FOR_STORAGE' not in (engine.folder/'access.ini').read_text()
            assert control('restore')=='ready'
            assert control('query')=='0'
            assert 'Проверено настроек' in ask('Повтори приём Строки')
            assert control('query')=='1'
            ask('Удали приём Строки')
            assert 'Такого приёма нет' in ask('Повтори приём Строки')
            assert 'Title' in ask('Покажи поля в окне LunaCheckDemo')
            status=ask('Введи «Тестовый  Заголовок» в поле «Title» в окне LunaCheckDemo')
            assert control('text')=='1' and 'проверен' in status
            assert control('text')=='1'
            assert 'пустое' in ask('Введи «Другой» в поле «Title» в окне LunaCheckDemo')
            assert 'ручной' in ask('Введи «Другой» в поле «Secret» в окне LunaCheckDemo')
            assert control('text')=='1'
            assert 'NOT_FOR_STORAGE' not in (engine.folder/'access.ini').read_text()
            print('PASS')
        finally:
            engine.close()
            child.terminate()

if __name__=='__main__':
    test()
