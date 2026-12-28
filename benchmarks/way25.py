"""One disposable Wayland window per block. Use PYTHONPATH=<checkout>/src:. """
import os,sys,json,time,tempfile,re
from pathlib import Path
from time import perf_counter as now

cities='Франции Париж Италии Рим Германии Берлин Японии Токио Канады Оттава Испании Мадрид Португалии Лиссабон Австрии Вена Венгрии Будапешт Швеции Стокгольм Норвегии Осло Финляндии Хельсинки Дании Копенгаген Польши Варшава Чехии Прага Греции Афины Турции Анкара Китая Пекин Таиланда Бангкок Египта Каир Кубы Гавана Ирландии Дублин Исландии Рейкьявик Бельгии Брюссель Румынии Бухарест Болгарии София Армении Ереван Грузии Тбилиси Сербии Белград Перу Лима'.split()
names='Анна Борис Вера Глеб Дина Егор Жанна Зоя Илья Кира Лев Маша Нина Олег Павел Рита Саша Таня Фёдор Юлия Яна Артём Валя Галя Даня Женя Инна Катя Лена Миша'.split()
def cases(i):
    a,b,c=(names[(i+j)%30] for j in range(3))
    return [(f'Назови столицу {cities[i*2]}? Ответь одним словом.',cities[i*2+1]),
            (f'В очереди {b} стоит перед {c}, а {a} перед {b}. Затем первый и последний поменялись местами. Кто теперь '+('последний' if i%2 else 'первый')+'? Ответь одним словом.',a if i%2 else c)]
def exact(text,expected):
    return text.strip(' \n.!*').casefold()==expected.casefold()
def score(samples,expected,final):
    if not exact(final,expected):return
    for stamp,text in samples:
        if exact(text,expected):return stamp
if __name__=='__main__':
    assert score([(1.6,'…'),(2.1,'Ответ'),(3.4,'Осло')],'Осло','Осло')==3.4
    idx,lo,hi=map(int,sys.argv[1:4])
    tmp=tempfile.TemporaryDirectory()
    root=Path(tmp.name)
    os.environ.update(HOME=str(root),QT_QPA_PLATFORM='wayland',**{'XDG_'+k+'_HOME':str(root/k) for k in ('CONFIG','DATA','CACHE','STATE')})
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QSettings,Qt,QEvent,QObject
    from PySide6.QtTest import QTest
    from luna.ui import Window,ASSETS
    from luna.config import profiles,VERSION,build_id
    app=QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet((ASSETS/'style.qss').read_text())
    model=list(profiles())[idx]
    pref=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    for k,v in [('model',model),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:pref.setValue(k,v)
    pref.sync()
    class Monitor(QObject):
        dirty=False
        def eventFilter(self,obj,ev):
            if ev.type()==QEvent.Paint:self.dirty=True
            return False
    monitor=Monitor()
    start=now()
    w=Window(root)
    w.show()
    w.view.viewport().installEventFilter(monitor)
    def pump():
        app.processEvents()
        time.sleep(.003)
    def run(j,k,q,expected):
        w.create()
        pump()
        w.input.setPlainText(q)
        enter=now()
        samples=[]
        monitor.dirty=False
        QTest.keyClick(w.input,Qt.Key_Return)
        assert w.job
        trace=w.job.trace
        done=None
        while done is None or now()-done<.15:
            pump()
            if now()-enter>180:raise TimeoutError
            if not w.job and done is None:done=now()
            v=w.view
            if monitor.dirty and v.bubbles and v.bubbles[-1][1] and v.isVisible():
                monitor.dirty=False
                frame=v.bubbles[-1][0]
                cur=frame.firstCursorPosition()
                if not v.viewport().rect().intersects(v.cursorRect(cur)):continue
                cur.setPosition(frame.lastPosition(),cur.MoveMode.KeepAnchor)
                if not v.viewport().rect().intersects(v.cursorRect(cur)):continue
                text=cur.selectedText().replace('\u2029',' ').strip().removeprefix('Luna').strip()
                if text and (not samples or samples[-1][1]!=text):samples.append((now()-enter,text))
        assert w.engine.model==model
        final=w.history[-1][1]
        fact=score(samples,expected,final)
        print(json.dumps(dict(build=build_id(),model=idx,task=k,id=j,ready=ready,first=samples[0][0] if samples else None,
            fact=fact,correct=exact(final,expected),length=len(final),end=done-enter,paint=trace.last_paint,
            pause=max((b[0]-a[0] for a,b in zip(samples,samples[1:])),default=None),
            calls=trace.calls,measured=trace.inference)),flush=True)
    try:
        while w.job or w.intro:pump()
        ready=now()-start
        for j in range(lo,hi):
            if w.engine.resources.load.pressure:raise SystemExit("resource pressure")
            for k,(q,a) in enumerate(cases(j)):run(j,k,q,a)
    finally:
        w.close()
