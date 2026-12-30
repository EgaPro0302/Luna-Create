"""Exercise a real Luna window with disposable data and keyboard events."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter as now,sleep
import sys

from PySide6.QtCore import QSettings,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from benchmarks.guard251 import Guard,log
from benchmarks.modes_guard import Cooler,limits
from benchmarks.modes25 import ticks,strict
from luna import binding
from luna.qwen35 import PROFILE
from luna.thinking import AUTO,DEEP,FAST
from luna.ui import Window,ASSETS


def run(root,guard,group):
    os.environ.update(LUNA_SYNTHETIC='1',LUNA_PREFIX_LAB='idle')
    settings=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    for k,v in [('model',PROFILE),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:
        settings.setValue(k,v)
    settings.sync()
    boot=now()
    w=Window(root)
    startup=w.job
    w.show()

    def pump():
        app.processEvents()
        sleep(.004)
        guard.check()
        if now()-boot>380:
            raise TimeoutError('Window test timed out')

    def recover():
        t=now()
        while True:
            pump()
            m=w.engine.resources.load
            if now()-t>90:
                raise TimeoutError('No recovery')
            if now()-t>=16 and m.cpu_temp is not None and m.cpu_temp<59 and not m.pressure:
                return
            QTest.qWait(150)

    def switch(mode):
        picker=w.thinking_picker
        assert picker.isEnabled()
        picker.setCurrentIndex(picker.findData(mode))
        picker.activated.emit(picker.currentIndex())
        assert w.engine.thinking==mode and w.engine.process.pid==pid
        binding.check(w.engine)

    def ask(name,mode,prompt,key,stop=False):
        if w.history:
            QTest.mouseClick(w.new,Qt.LeftButton)
            pump()
        switch(mode)
        w.input.setPlainText(prompt)
        pump()
        log(kind='begin',case=name,mode=mode)
        cpu=ticks(pid)
        start=now()
        QTest.keyClick(w.input,Qt.Key_Return)
        active=w.job
        assert active and active.args and not w.thinking_picker.isEnabled()
        trace=active.trace
        cancelled=None
        hidden=False
        while w.job:
            pump()
            if trace.inference and trace.inference[-1].get('thinking_observed'):
                hidden=True
            if stop and hidden and cancelled is None:
                assert not w.partial.strip()
                cancelled=now()
                QTest.mouseClick(w.go,Qt.LeftButton)
        done=now()
        QTest.qWait(140)
        binding.check(w.engine)
        assert w.engine.process.pid==pid and w.thinking_picker.isEnabled()
        assert not active.error,active.error
        final=w.history[-1][1] if w.history and w.history[-1][0]=='assistant' else ''
        row=trace.inference[-1] if trace.inference else {}
        status='cancelled' if active.cancelled else 'ok'
        data=trace.finish(status)
        good=strict(final,key) if key else False
        assert '<think>' not in final and '</think>' not in final and 'reasoning_content' not in str(data)
        log(kind='result',case=name,mode=mode,elapsed=done-start,first=trace.ttft,first_paint=trace.first_paint,
            last_paint=trace.last_paint,first_draw=trace.first_draw,reasoning_chunks=row.get('reasoning_chunks',0),
            budget=row.get('thinking_budget',0),status=status,exact=good,hidden=hidden,
            confirmed=row.get('confirmed'),calls=trace.calls,rate=data['rate'],cpu_s=ticks(pid)-cpu,
            stop_s=done-cancelled if cancelled else None,slot_idle='idle_confirmed' in row,answer=final,
            visible=w.windowHandle().isExposed() and w.view.isVisible(),cache=row.get('cache_n'),
            prompt=row.get('prompt_n'),template=row.get('template_tokens'),predicted=row.get('predicted_n'))
        if stop:
            assert cancelled and active.cancelled and trace.ttft is None and 'idle_confirmed' in row
        else:
            assert status=='ok' and final and trace.ttft is not None
            if mode==DEEP:
                assert hidden
            if mode==FAST or name in ('fact','exact','after-stop'):
                assert not hidden
        return good

    try:
        while w.job or w.intro or not w.windowHandle().isExposed():
            pump()
        proof=w.engine.proof
        assert proof and proof['confirmed'] and proof['per_request_thinking'] and proof['alias']==PROFILE
        pid=w.engine.process.pid
        log(kind='ready',engine=proof['engine'],model=proof['weights'][0]['sha256'],load=now()-boot,
            platform=app.platformName(),prefix=startup.prefix,exposed=w.windowHandle().isExposed())
        with Cooler(w.engine.process,guard):
            if group=='stop':
                ask('stop',DEEP,'Объясни, как спроектировать базу данных для библиотеки.',None,True)
                recover()
                assert ask('after-stop',FAST,'Назови столицу Чехии одним словом.','прага')
            elif group=='chat':
                assert ask('fact',AUTO,'Назови столицу Австрии одним словом.','вена')
                assert ask('exact',AUTO,'Сколько минут проходит с 22:35 до 00:15? Ответь числом.','100')
                recover()
                ask('easy',FAST,'Кто старше, Аня или Ева, если Ева младше Ани? Только имя.','аня')
                recover()
                ask('logic',AUTO,'Никита старше Антона, а Антон старше Льва. Кто старше всех? Только имя.','никита')
                recover()
                ask('deep',DEEP,'Никита старше Антона, а Антон старше Льва. Кто старше всех? Только имя.','никита')
            else:
                raise ValueError('choose stop or chat')
    finally:
        if w.job:
            w.job.requestInterruption()
            w.engine.cancel_request()
            start=now()
            while w.job and now()-start<15:
                app.processEvents()
                sleep(.02)
        w.close()


if __name__=='__main__':
    limits()
    with TemporaryDirectory() as folder:
        os.environ.update(HOME=folder,**{'XDG_'+k+'_HOME':str(Path(folder)/k) for k in ('CONFIG','DATA','CACHE','STATE')})
        app=QApplication([])
        app.setStyle('Fusion')
        app.setStyleSheet((ASSETS/'style.qss').read_text())
        with Guard() as guard:
            run(Path(folder),guard,sys.argv[1])
