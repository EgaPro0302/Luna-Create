"""One real Wayland window, generated fixtures. No screenshots, no portal."""
import os,sys,tempfile
from time import perf_counter as clock,sleep
from pathlib import Path
from benchmarks.guard251 import Guard,log,run_id
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings,Qt,QEvent,QObject,QMimeData
from PySide6.QtGui import QImage,QPainter,QFont
from PySide6.QtTest import QTest
from luna.config import profiles,build_id
from luna.vision import NAME
from luna.qwen35 import VISION
from luna.access import Access
from luna.ui import Window,ASSETS
from luna import metrics
metrics.RUN_ID=run_id

CASES=[
 ('Назови столицу Австрии одним словом.','вена'),
 ('Назови столицу Чехии одним словом.','прага'),
 ('Какой газ растения поглощают при фотосинтезе? Ответь одним словом.','углекислый'),
 ('Сколько дней в неделе? Ответь одним словом.','семь'),
 ('Какой океан самый большой? Ответь одним словом.','тихий'),
 ('Как называется спутник Земли? Ответь одним словом.','луна')]
class Monitor(QObject):
    dirty=False
    def eventFilter(self,obj,ev):
        if ev.type()==QEvent.Paint:self.dirty=True
        return False

def run(root,guard,i,mode,delay,case):
    models=[*profiles(),NAME,VISION]
    settings=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    for k,v in [('model',models[i if i<3 else 0]),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:
        settings.setValue(k,v)
    settings.sync()
    if i>=3:
        a=Access(root).settings()
        a.setValue('visionModel',models[i])
        a.sync()
    monitor=Monitor()
    boot=clock()
    os.environ['LUNA_SYNTHETIC']='1'
    if mode in ('B','C'):os.environ['LUNA_PREFIX_LAB']=mode
    if mode=='roi':os.environ['LUNA_ROI_LAB']='1'
    if mode=='word':os.environ['LUNA_WORD_LAB']='1'
    w=Window(root)
    startup=w.job
    w.show()
    w.view.viewport().installEventFilter(monitor)
    ready=loader=None
    def pump():
        app.processEvents()
        if loader and (w.closing or tuple(w.paths())!=loader.paths):loader.cancel()
        sleep(.003)
        guard.check()
        if clock()-boot>195:raise TimeoutError
    def pause(seconds):
        until=clock()+seconds
        while clock()<until:pump()
    def enter(q):
        w.input.setPlainText(q)
        start=clock()
        QTest.keyClick(w.input,Qt.Key_Return)
        return start
    def answer(idx,state,q,expected,stop=None):
        samples=[]
        monitor.dirty=False
        start=enter(q)
        log(kind='submit',profile=idx,state=state,mode=mode,case=case,enter=start)
        trace=done=None
        while done is None or clock()-done<.15:
            if w.job and w.job.args and not w.job.cancelled:trace=w.job.trace
            pump()
            if not w.job and done is None:done=clock()
            v=w.view
            if not (monitor.dirty and v.bubbles and v.bubbles[-1][1] and v.isVisible()
                    and w.windowHandle().isExposed()):continue
            monitor.dirty=False
            frame=v.bubbles[-1][0]
            cur=frame.firstCursorPosition()
            if not v.viewport().rect().intersects(v.cursorRect(cur)):continue
            cur.setPosition(frame.lastPosition(),cur.MoveMode.KeepAnchor)
            if not v.viewport().rect().intersects(v.cursorRect(cur)):continue
            text=cur.selectedText().replace('\u2029',' ').strip().removeprefix('Luna').strip()
            if text and (not samples or samples[-1][1]!=text):samples.append((clock()-start,text))
        final=w.history[-1][1] if w.history and w.history[-1][0]=='assistant' else ''
        def exact(text):
            value=text.strip().casefold()
            return (value.split('=')[-1].strip() if idx>=3 else value)==expected
        good=exact(final)
        fact=next((t for t,x in samples if good and (exact(x) or x.startswith(final.strip()+' Luna '))),None)
        e=w.engine if idx<3 else w.engine.vision
        calls=trace.inference if trace else []
        pid=e.process.pid if e and e.process else None
        log(kind='answer',profile=idx,state=state,mode=mode,case=case,requested_pause=delay,expected=expected,
            boot=boot,ready=ready,enter=start,stop=stop,accepted=bool(trace),samples=samples,
            response=final,correct=good,meaning=fact,phrase=fact,chars=len(final),end=done-start,
            paint=trace.last_paint if trace else None,pid=pid,attempts=calls,
            trace=trace.finish('ok' if final else 'error') if trace else None,
            matches=bool(e and e.model==models[idx]),wayland=app.platformName())
    try:
        if mode!='cold':
            while (w.job and not (mode=='C' and startup.server_ready)) or w.intro:pump()
            ready=getattr(startup,'server_ready',None) or clock()
            log(kind='ready',profile=i,ready=ready-boot,pid=w.engine.process.pid if w.engine.process else None,
                proof=getattr(w.engine,'proof',None),status=w.notice.text())
            if not w.engine.process or w.engine.process.poll() is not None:raise RuntimeError('startup')
        if i>=3:
            for n in ((0,) if mode.endswith("single") else (0,1,0)):
                w.create()
                img=QImage(640,150,QImage.Format_RGB32)
                img.fill(Qt.white)
                p=QPainter(img)
                p.setFont(QFont('DejaVu Sans',24))
                p.drawText(210,85,f'{31+n} + 7 =')
                p.end()
                data=QMimeData()
                data.setImageData(img)
                w.input.insertFromMimeData(data)
                assert w.paths()
                if mode.startswith('attach') and not w.engine.vision:
                    from benchmarks.attach251 import AttachmentLoad
                    loader=AttachmentLoad(w)
                pause(delay)
                answer(i,'image'+str(n),'Реши пример на фото',str(38+n))
            return
        pause(delay)
        answer(i,'cold' if mode=='cold' else 'ready',*CASES[case])
        log(kind='prefix',detail=getattr(startup,'prefix',None),server_ready=getattr(startup,'server_ready',None))
        if mode=='short':
            w.create()
            answer(i,'second',*CASES[1])
        if mode in ('stop','stream','sent','prefill'):
            for stage in (['input','stream'] if mode=='stop' else [mode]):
                w.create()
                prompt='Подробно объясни механизм образования осадков в атмосфере.'
                start=enter(prompt if mode=='stop' else 'Почему море солёное?')
                trace=w.job.trace
                def reached():
                    if stage=='stream':return bool(w.partial)
                    if stage=='input':return bool(trace.inference)
                    if stage=='sent':return trace.inference and 'send' in trace.inference[-1]
                    return (w.engine.slots.prefill or 0)>start
                while w.job and not reached():pump()
                if not w.job:
                    log(kind='missed_stop',stage=stage)
                    continue
                pid=w.engine.process.pid
                stop=clock()
                QTest.mouseClick(w.go,Qt.LeftButton)
                answer(i,stage,*CASES[1],stop=stop)
                log(kind='cancel',stage=stage,pid=pid,stop=stop,enter=start,trace=trace.finish('cancelled'))
        if mode=='switch':
            for idx in (0,1,2):
                w.create()
                item=w.model_picker.findData(models[idx])
                w.model_picker.setCurrentIndex(item)
                stamp=clock()
                w.model_picker.activated.emit(item)
                answer(idx,'switch',*CASES[idx+3])
                log(kind='switch',profile=idx,selected=stamp)
    finally:
        if loader:
            loader.cancel()
            loader.thread.join()
        w.close()
        while w.job:
            app.processEvents()
            sleep(.01)

if __name__=='__main__':
    app=QApplication([])
    assert app.platformName()=='wayland'
    app.setStyle('Fusion')
    app.setStyleSheet((ASSETS/'style.qss').read_text())
    with Guard() as guard,tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp),guard,int(sys.argv[1]),sys.argv[2],float(sys.argv[3]),int(sys.argv[4]))
