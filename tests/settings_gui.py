"""Real widget interactions with isolated settings. No Portal calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QTabWidget,QPushButton,QComboBox
from luna.ui import Window,ASSETS
from luna.config import available_models

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())

def choose(code):
    def change():
        d=app.activeModalWidget()
        tabs=d.findChild(QTabWidget)
        tabs.setCurrentIndex(1)
        print(code,d.width(),d.height(),flush=True)
        box=d.findChild(QComboBox,'permissionPreset')
        box.setCurrentIndex(box.findData(code))
        next(b for b in d.findChildren(QPushButton) if b.text()=='Сохранить').click()
    QTimer.singleShot(50,change)
    w.access.click()
    app.processEvents()
    assert a.preset==code

with TemporaryDirectory() as tmp, patch('luna.engine.Engine.start'):
    root=Path(tmp)
    w=Window(root)
    try:
        w.show()
        while w.job:
            app.processEvents()
        a=w.engine.access
        w.engine.tool_root=str(root)
        assert w.engine.model==available_models()[-1]
        assert w.vision_picker.currentIndex()==w.vision_picker.count()-1
        assert not hasattr(w,'sources')
        with patch.object(w.engine.screen,'start') as start:
            w.observe_on_start()
            start.assert_not_called()
            a.settings().setValue('observeOnStart',True)
            w.observe_on_start()
            start.assert_called_once()
            choose('all')
            assert a.allows(root,'write_file') and a.settings().value('control',False,type=bool)
            choose('read')
            assert a.allows(root,'read_file') and not a.allows(root,'write_file')
            assert not a.settings().value('control',False,type=bool)
            choose('deny')
            assert not a.allows(root,'read_file')
            start.reset_mock()
            w.observe_on_start()
            start.assert_not_called()
            choose('all')
            start.assert_called_once()
            if w.vision_picker.count()>1:
                w.vision_picker.setCurrentIndex(0)
                w.vision_picker.activated.emit(0)
                assert a.settings().value('visionModel')==w.vision_picker.itemData(0)
        print('settings OK')
    finally:
        w.close()
