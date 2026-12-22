"""Differentiate similar records, refresh a changed source, and interrupt twice."""
import os
from pathlib import Path
import tempfile
import time
from random import Random

from PySide6.QtWidgets import QApplication
from luna.ui import ASSETS, Window

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait(until=lambda: w.job is None,timeout=100):
    deadline = time.monotonic()+timeout
    while not until():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<deadline
    app.processEvents()


def ask(question,*expected):
    start = time.monotonic()
    w.input.setPlainText(question)
    w.go.click()
    wait()
    role,text,source = w.history[-1]
    print(question,role,text,source,w.notice.text(),round(time.monotonic()-start,2),flush=True)
    assert role=='assistant' and not w.notice.text()
    assert all(value.casefold() in ''.join(text.casefold().split()) for value in expected)
    return text


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    source = root/'Реестр поставок.TXT'
    rng = Random(1977)
    samples = {}
    with source.open('w',encoding='utf-8-sig',newline='\r\n') as f:
        for i in range(100000):
            code = rng.randrange(100000,999999)
            f.write(f'Заявка ВЕКТОР{i:06d}. Номер поставки {code}.\n')
            if i in (121,49937,99765):
                samples[i]=str(code)
    print('bytes',source.stat().st_size, 'samples',samples)
    w=Window(root)
    w.show()
    try:
        wait()
        w.set_files([str(source)])
        for i,num in samples.items():
            ask(f'Какой номер поставки по заявке ВЕКТОР{i:06d}? Только число.',num)
            assert num in w.engine.excerpts
        w.input.setPlainText('Запомни: Мой город — Псков.')
        w.send()
        w.close()
        app.processEvents()
        w=Window(root)
        w.show()
        wait()
        assert w.paths()==[str(source)] and len(w.history)==6
        schedule=root/'Рейс.txt'
        schedule.write_text('Рейс до Твери. Время отправления 08:35.',encoding='cp1251')
        w.set_files([str(schedule)])
        ask('Назови мой город из памяти и время отправления из файла.','псков','08:35')
        ts=schedule.stat().st_mtime_ns
        schedule.write_text('Рейс до Твери. Время отправления 19:42.',encoding='cp1251')
        os.utime(schedule,ns=(ts,ts))
        text=ask('Какое сейчас время отправления в обновлённом файле? Ответь только временем.','19:42')
        assert '08:35' not in text and '08:35' not in w.engine.excerpts
        w.set_files([])
        for i in range(2):
            w.create()
            w.input.setPlainText('Напиши подробный рассказ об океане, не менее 500 слов.')
            w.send()
            wait(lambda:len(w.partial)>30 or not w.job)
            assert w.job,(w.history[-1],w.notice.text(),w.state.text())
            server=w.engine.process
            t=time.monotonic()
            w.go.click()
            wait(timeout=8)
            assert server.poll() is not None and w.history[-1][1].endswith('[Ответ прерван]')
            print('stop',i+1,round(time.monotonic()-t,3))
            ask('Сколько будет восемь плюс пять? Только число.','13')
            assert w.engine.process.pid!=server.pid
        print('Records OK')
    finally:
        w.close()
        wait(timeout=10)
