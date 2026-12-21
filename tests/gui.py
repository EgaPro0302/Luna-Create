from luna.ui import *
import tempfile,time

Path('screenshots').mkdir(exist_ok=True)
app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
def wait():
    start = time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.015)
        assert time.monotonic()-start<150
    app.processEvents()
    print(w.state.text(),w.notice.text(),w.history[-1:] or '',flush=True)

with tempfile.TemporaryDirectory() as folder:
    w = Window(Path(folder))
    w.show()
    wait()
    w.resize(900,620)
    app.processEvents()
    w.grab().save('screenshots/small.png')
    if '--full' in sys.argv:
        assert not w.notice.text()
        w.resize(1180,780)
        app.processEvents()
        w.grab().save('screenshots/Luna.png')
        w.input.setPlainText('Привет! Как тебя зовут? Ответь кратко.')
        w.send()
        wait()
        assert w.history[-1][0]=='assistant'
        with tempfile.NamedTemporaryFile(dir=QStandardPaths.writableLocation(QStandardPaths.DesktopLocation),suffix='.txt',prefix='Luna-test-',mode='w') as f:
            f.write('Встреча команды перенесена на 17 мая в 14:30. Место встречи — кабинет 312.')
            f.flush()
            w.path = f.name
            w.input.setPlainText('Во сколько состоится встреча команды?')
            w.send()
            wait()
            assert w.history[-1][0]=='assistant' and '14:30' in w.history[-1][1] and 'строка 1' in w.history[-1][2]
        w.grab().save('screenshots/chat.png')
        w.create()
        assert not w.history
        w.list.setCurrentRow(1)
        assert len(w.history)==4
        if app.platformName()=="offscreen":
            w.copy_last()
            assert QApplication.clipboard().text()==w.history[-1][1]
        w.input.setPlainText('Напиши длинную сказку')
        w.send()
        QTimer.singleShot(400,w.action)
        wait()
        assert 'остановлен' in w.notice.text()
    w.close()
    app.processEvents()
