"""Measure the real Qt composer and each actual server using temporary profiles."""
import json, resource, sys, tempfile, time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QSettings
from PySide6.QtTest import QTest
from luna.config import MODEL,LARGER_MODEL,VERSION,public_name
from luna.qwen35 import PROFILE
from luna.ui import Window

class Bench(Window):
    def authorize(self,request):
        request["done"].set()

def wait(seconds):
    deadline=time.monotonic()+seconds
    while window.job or window.pending_enter:
        app.processEvents()
        time.sleep(.003)
        if time.monotonic()>deadline:
            raise TimeoutError
    app.processEvents()

def snap():
    load=window.engine.resources.load
    return dict(cpu=load.luna_cpu,temp=load.cpu_temp,rss_mib=round(load.rss/1048576,1))

def ask(text,stop=False):
    window.input.setPlainText(text)
    start=time.monotonic()
    QTest.keyClick(window.input,Qt.Key_Return)
    job=window.job
    assert job and job.args
    first=None
    if stop:
        while window.job and not window.partial and time.monotonic()-start<20:
            app.processEvents()
            time.sleep(.004)
        first=time.monotonic()-start
        if window.job:
            window.action()
    wait(45)
    elapsed=time.monotonic()-start
    return dict(query=text,time=round(elapsed,4),first_token=first,
                stop=round(elapsed-first,4) if stop and job.cancelled else None,
                calls=job.trace.calls,result='stop' if job.cancelled else 'error' if job.error else job.outcome,
                verified=(window.history[-1][1]=='100' if not stop else bool(job.cancelled and job.trace.calls)),
                **snap())

if __name__=='__main__':
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    model=(MODEL,LARGER_MODEL,PROFILE)[int(sys.argv[1])]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        QSettings(str(path/'window.ini'),QSettings.IniFormat).setValue('model',model)
        start=time.monotonic()
        window=Bench(path)
        window.effects['launch']=False
        window.show()
        wait(60)
        cold=time.monotonic()-start
        ready=bool(window.engine.process and window.engine.process.poll() is None)
        print(json.dumps(dict(profile=public_name(model),version=VERSION,ready=ready,cold=cold,**snap())),flush=True)
        for i in range(10):
            print(json.dumps(ask('Сколько минут проходит с 22:35 до 00:15? Ответь числом.'),ensure_ascii=False),flush=True)
        if ready:
            print(json.dumps(ask('Напиши длинный рассказ о путешествии на воздушном шаре.',True),ensure_ascii=False),flush=True)
        window.close()
        app.processEvents()
        print(json.dumps(dict(peak_parent_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                              peak_child_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))
