"""Native scrollbar, prompt navigation, bookmarks and user-facing model labels."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
import os
import json
from PySide6.QtCore import Qt,QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from luna.ui import ASSETS,Window
from luna.config import MODEL,model_identity

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w = Window(Path(tmp))
    w.sound.play = Mock()
    w.resize(1600,900)
    w.show()
    try:
        w.effects['reduce'] = True
        with w.db:
            for i in range(42):
                q = f'{i+1}. Как лучше подготовиться к поездке на Алтай?'
                answer = 'Начни с маршрута и выбери даты. Заранее забронируй жильё и проверь прогноз погоды перед выездом.'
                for role,body in [('user',q),('assistant',answer)]:
                    mid = w.db.execute("INSERT INTO messages VALUES(NULL,?,?,?,'')",(w.chat,role,body)).lastrowid
                data = dict(model='Luna Lite',total=1.1,rate=22,models=[model_identity(MODEL)])
                w.db.execute('INSERT INTO response_metrics VALUES(?,?)',(mid,json.dumps(data)))
        w.reload(w.chat)
        QTest.qWait(300)
        nav = w.kit.requests
        bar = w.view.verticalScrollBar()
        assert nav.isVisible() and len(nav.items)==42
        assert w.view.viewport().width() in range(810,824),w.view.viewport().size()
        assert bar.mapTo(w,QPoint(bar.width(),0)).x()==w.width()
        assert 'Qwen' not in w.view.toPlainText() and 'Luna Lite' in w.view.toPlainText()
        QTest.mouseMove(nav,QPoint(8,6))
        QTest.qWait(80)
        assert nav.card.isVisible() and nav.lines[0].text().startswith('1.')
        assert 'маршрута' in nav.lines[1].text()
        nav.pin.click()
        assert nav.items[0][1] in nav.saved
        QTest.mouseClick(nav.card,Qt.LeftButton)
        assert bar.value()<30 and w.count==84
        QTest.mouseClick(nav,Qt.LeftButton,pos=QPoint(9,6+12*4))
        assert bar.value()>100 and nav.active==4
        QTest.mouseMove(nav,QPoint(7,6+12*5))
        QTest.qWait(80)
        if dest:=os.getenv('LUNA_SCREEN_DIR'):
            w.grab().save(dest+'/requests.png')
        w.reload(w.chat)
        assert nav.items[0][1] in nav.saved
        w.toggle.click()
        assert w.sound.play.called
        w.effects['uiAudio'] = False
        w.sound.play.reset_mock()
        w.kit.reopen.click()
        assert not w.sound.play.called
        w.create()
        QTest.qWait(90)
        assert not nav.isVisible() and not nav.card.isVisible()
        print('42 prompts, hover, bookmarks, jump, scroll and mute OK')
    finally:
        w.close()
