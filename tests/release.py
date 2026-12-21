"""End-to-end check with the real local model and isolated app data."""
import tempfile
import time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from luna.ui import Window, ASSETS
from luna.dialogs import Files, Settings, Memory
from luna.context import build

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)
shots = Path('screenshots')
shots.mkdir(exist_ok=True)
beats = []
timer = QTimer()
timer.timeout.connect(lambda:beats.append(time.monotonic()))
timer.start(40)


def wait():
    start = time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<180
    app.processEvents()
    print(round(time.monotonic()-start,2),w.state.text(),w.notice.text(),w.usage.text(),flush=True)
    assert 'Нет связи' not in w.state.text()


def ask(q,*required):
    n = len(beats)
    w.input.setPlainText(q)
    w.send()
    wait()
    print(w.history[-1],flush=True)
    assert len(beats)>n
    assert w.history[-1][0]=='assistant'
    for s in required:
        assert s.casefold() in w.history[-1][1].casefold(),s


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    w = Window(root)
    w.show()
    try:
        wait()
        w.input.setPlainText('Запомни: Мой любимый цвет — бирюзовый.')
        w.send()
        editor = Memory(w)
        editor.search.setText('цвет')
        assert editor.rows.count()==1
        editor.rows.setCurrentRow(0)
        editor.kind.setCurrentText('Предпочтения')
        editor.store()
        editor.show()
        app.processEvents()
        editor.grab().save(str(shots/'memory.png'))
        editor.close()
        settings = Settings(w)
        settings.show()
        app.processEvents()
        settings.grab().save(str(shots/'settings.png'))
        settings.close()
        ask('Мой парусник называется «Рубин». Ответь одним словом: принято.')
        key = w.chat
        with w.db:
            for i in range(5):
                w.db.execute("INSERT INTO messages(chat,role,body,source) VALUES(?,'user',?,'')",
                             (key,f'Вопрос {i} о поездках'))
        w.create()
        w.settings.setValue('size',13)
        w.resize(1020,700)
        w.close()
        app.processEvents()
        w = Window(root)
        w.show()
        wait()
        assert w.list.count()==2 and w.settings.value('size',type=int)==13
        assert w.db.execute('SELECT count(*) FROM messages WHERE chat=?',(key,)).fetchone()[0]==7
        ask('Какой мой любимый цвет? Одно слово.','бирюзов')
        assert w.db.execute('SELECT count(*) FROM digests').fetchone()[0]==1
        ask('Как называется мой парусник?','Рубин')
        a,b = root/'Альфа.txt',root/'Бета.md'
        a.write_text('Заказ Альфа. Код 7521.')
        b.write_text('Заказ Бета. Код 4389.')
        picker = Files(w,[a,b])
        picker.search.setText('Альфа')
        assert not picker.rows.item(0).isHidden() and picker.rows.item(1).isHidden()
        picker.apply()
        w.path = picker.selected
        ask('Укажи коды заказов Альфа и Бета по файлам.','7521','4389')
        assert all(p.name in w.history[-1][2] for p in (a,b))
        w.grab().save(str(shots/'multi.png'))
        with w.engine.client() as c:
            history = [('user','Книга читателя. '*100,''),('assistant','Понятно.','')]*30
            msgs,count,_ = build(c,w.engine.limit,history,'Что нового?',[],[],lambda:False)
            print('long context',count,len(msgs),flush=True)
            assert 5000<count<=w.engine.limit-512 and len(msgs)<60
            try:
                build(c,w.engine.limit,[],'один '*12000,[],[],lambda:False)
            except ValueError:
                pass
            else:
                raise AssertionError('Oversize query accepted')
        w.input.setPlainText('Напиши длинную сказку')
        w.send()
        QTimer.singleShot(300,w.action)
        wait()
        assert 'остановлен' in w.notice.text()
        w.create()
        ask('Сколько будет два плюс два? Ответь цифрой.','4')
        print('max event gap',max(y-x for x,y in zip(beats,beats[1:])),flush=True)
    finally:
        w.close()
        app.processEvents()
