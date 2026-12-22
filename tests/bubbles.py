from pathlib import Path
from tempfile import TemporaryDirectory
import os,time
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import ASSETS, Window
app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)
def wait():
    start=time.monotonic()
    while w.job or time.monotonic()-start<.32:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<10

with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w=Window(Path(tmp))
    w.show()
    wait()
    try:
        rows=[('user','Луна, чем займёмся сегодня?'),
              ('assistant','Давай начнём с **плана путешествия**. Куда ты хочешь поехать?'),
              ('user','Хочу на Алтай! Что взять с собой?'),
              ('assistant','Возьми тёплую одежду, удобную обувь и дождевик. В горах погода быстро меняется.')]
        def populate(messages):
            with w.db:
                w.db.executemany("INSERT INTO messages VALUES(NULL,?,?,?,'')",[(w.chat,*r) for r in messages])
            w.reload(w.chat)
            wait()
        populate(rows)
        if dest:=os.getenv('LUNA_SCREEN_DIR'):
            w.grab().save(dest+'/chat.png')
        assert [left for _,left,_ in w.view.bubbles]==[False,True,False,True]
        for frame,left,_ in w.view.bubbles:
            assert (frame.frameFormat().rightMargin()>0)==left
        assert w.view.find('Алтай')
        populate([('user','абв'*500),('assistant','```python\nprint(123)\n```\n\n| A | B |\n|---|---|\n| 2 | 4 |')])
        w.resize(900,620)
        wait()
        assert 'print(123)' in w.view.toPlainText()
        assert w.view.horizontalScrollBar().maximum()==0
        w.partial='Продолжаю'
        w.draw()
        w.partial+=' отвечать'
        w.draw()
        assert w.view.bubbles[-1][1] is True
        assert 'Продолжаю отвечать' in w.view.toPlainText()
        print('Bubbles OK')
    finally:
        w.close()
