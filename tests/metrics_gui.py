"""Real local generation, transcript reload and an inventory-only request."""
import json,tempfile,time,re,os
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from luna.config import MODEL
from luna.ui import Window,ASSETS

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait():
    deadline=time.perf_counter()+100
    while w.job:
        app.processEvents()
        time.sleep(.01)
        assert time.perf_counter()<deadline
    app.processEvents()
    assert not w.notice.text(),w.notice.text()


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    QSettings(str(root/'window.ini'),QSettings.IniFormat).setValue('model',MODEL)
    w=Window(root)
    try:
        w.show()
        wait()
        if dest:=os.getenv('LUNA_SCREEN_DIR'):
            w.grab().save(dest+'/Luna-start.png')
        w.input.setPlainText('Напиши короткую историю про маяк в двух предложениях.')
        w.send()
        assert '00:' in w.state.text()
        wait()
        data=json.loads(w.db.execute('SELECT data FROM response_metrics').fetchone()[0])
        print(data,flush=True)
        assert 0<data['ttft']<data['total'] and data['rate']>0
        assert data['startup'] is None and data['process_change']=='reused'
        assert 'tok/s' in w.view.toPlainText()
        text=w.history[-1][1]
        assert len(re.findall(r'[.!?]',text))==2 and not re.search('[a-zA-Z]',text),text
        assert 'маяк' in text.lower(),text
        print(text,flush=True)
        if dest:
            for _ in range(45):
                app.processEvents()
                time.sleep(.01)
            w.grab().save(dest+'/Luna-chat.png')
        desktop=root/'Desktop'
        desktop.mkdir()
        (desktop/'note.txt').touch()
        w.engine.tool_root=str(desktop)
        w.engine.desktop.inventory.root=desktop
        w.engine.access.grant(desktop,['list'])
        w.input.setPlainText('Сколько файлов на рабочем столе?')
        w.send()
        wait()
        data=json.loads(w.db.execute('SELECT data FROM response_metrics ORDER BY message DESC').fetchone()[0])
        assert data['rate'] is None and data['tools']>0
        assert w.history[-1][1]=='1'
        w.close()
        w=Window(root)
        w.show()
        wait()
        assert w.view.toPlainText().count('tok/s')==1
        assert 'Qwen' not in w.view.toPlainText()
        assert 'Luna Lite' in w.view.toPlainText()
        assert 'Qwen' not in w.kit.local.toolTip()
        print(app.platformName(),'metrics OK')
    finally:
        w.close()
