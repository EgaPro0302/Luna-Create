"""One real Wayland window, generated fixtures. No screenshots, no portal."""
import os,sys,tempfile
from time import perf_counter as clock,sleep
from unittest.mock import patch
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

from benchmarks.cases251 import SHORT as CASES

class Monitor(QObject):
    dirty=False
    owner=None
    def eventFilter(self,obj,ev):
        if ev.type()==QEvent.Paint:
            self.dirty=True
            self.owner=getattr(self.view,'paint_trace',None)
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
    if mode.split('-')[0] in ('B','C'):os.environ['LUNA_PREFIX_LAB']=mode[0]
    if mode.startswith('roi'):os.environ['LUNA_ROI_LAB']='1'
    if 'word' in mode:os.environ['LUNA_WORD_LAB']='1'
    if 'language' in mode:os.environ['LUNA_WORD_LAB']='language'
    w=Window(root)
    startup=w.job
    monitor.view=w.view
    w.show()
    w.view.viewport().installEventFilter(monitor)
    ready=loader=None
    submitted=False
    synthetic_vlm=[]
    from luna import vision
    describe=vision.describe
    def transcription(*args,**kwargs):
        result=describe(*args,**kwargs)
        synthetic_vlm.append(result)
        return result
    vlm_patch=patch.object(vision,'describe',transcription)
    if i>=3:vlm_patch.start()
    def pump():
        app.processEvents()
        if loader and (w.closing or (not submitted and tuple(w.paths())!=loader.paths)):loader.cancel()
        sleep(.003)
        guard.check()
        if clock()-boot>195:
            log(kind='timeout')
            raise TimeoutError
    def pause(seconds):
        until=clock()+seconds
        while clock()<until:pump()
    def enter(q):
        w.input.setPlainText(q)
        start=clock()
        QTest.keyClick(w.input,Qt.Key_Return)
        return start
    def answer(idx,state,q,expected,stop=None):
        qid=CASES.index((q,expected)) if idx<3 else state
        samples=[]
        prior_samples=[]
        synthetic_vlm.clear()
        load='pressure' if w.engine.resources.load.pressure else 'ordinary'
        monitor.dirty=False
        start=enter(q)
        log(kind='submit',profile=idx,state=state,mode=mode,case=qid,enter=start,requested_pause=delay,load=load)
        trace=done=None
        while done is None or clock()-done<.15:
            if w.job and w.job.args and not w.job.cancelled:
                trace=w.job.trace
                active=w.job
            if w.engine.resources.load.pressure:load='pressure'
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
            dest=samples if trace and monitor.owner is trace else prior_samples
            if text and (not dest or dest[-1][1]!=text):dest.append((clock()-start,text))
        final=w.history[-1][1] if w.history and w.history[-1][0]=='assistant' else ''
        def exact(text):
            value=text.strip().casefold()
            return (value.split('=')[-1].strip() if idx>=3 else value)==expected
        good=exact(final)
        failed=bool(trace and active.error)
        status=('error' if failed else 'cancelled' if trace and active.cancelled else 'ok' if trace and final else 'unknown')
        fact=next((t for t,x in samples if good and (exact(x) or x.startswith((final.strip()+' Luna ',final.strip()+' Источник · ')))),None)
        e=w.engine if idx<3 else w.engine.vision
        calls=trace.inference if trace else []
        pid=e.process.pid if e and e.process else None
        log(kind='answer',profile=idx,state=state,mode=mode,case=qid,requested_pause=delay,expected=expected,
            boot=boot,ready=ready,enter=start,stop=stop,accepted=bool(trace),samples=samples,
            observed=bool(samples),prior_samples=prior_samples,load=load,status=status,error=failed,
            synthetic_transcription=synthetic_vlm,route=trace.route if trace else None,
            response=final,correct=good,meaning=fact,phrase=fact,chars=len(final),end=done-start,
            paint=trace.last_paint if trace else None,pid=pid,attempts=calls,
            trace=trace.finish(status) if trace else None,
            matches=bool(e and e.model==models[idx]),wayland=app.platformName())
    try:
        if mode!='cold':
            while (w.job and not (mode.startswith('C') and startup.server_ready)) or w.intro:pump()
            ready=getattr(startup,'server_ready',None) or clock()
            log(kind='ready',profile=i,ready=ready-boot,pid=w.engine.process.pid if w.engine.process else None,
                proof=getattr(w.engine,'proof',None),status=w.notice.text())
            if not w.engine.process or w.engine.process.poll() is not None:raise RuntimeError('startup')
        if mode=='files':
            # No external desktop action. Only a new, empty, synthetic folder.
            assert i==0
            files=root/'fixtures'
            files.mkdir()
            path=files/'probe.txt'
            material='Билет 742'
            w.engine.access.grant(files)
            w.engine.tool_root=str(files)
            first=w.chat
            queries=[
                ('write','Создай файл probe.txt и запиши туда «Билет 742»','Файл создан · probe.txt'),
                ('clarify','Прочитай probe.txt, если выполнено условие','Какое условие проверить?'),
                ('read','Прочитай probe.txt',material)]
            for step,q,expected in queries:
                if step=='clarify':
                    w.create()
                    assert w.chat!=first
                if step=='read':
                    w.reload(first)
                    assert w.chat==first
                assert w.model_picker.currentData()==models[i]==w.engine.model
                monitor.dirty=False
                start=enter(q)
                assert w.job
                job=w.job
                trace=job.trace
                seen=None
                while w.job or seen is None:
                    pump()
                    if clock()-start>8:break
                    if not monitor.dirty or monitor.owner is not trace:continue
                    monitor.dirty=False
                    v=w.view
                    if not (v.isVisible() and w.windowHandle().isExposed() and v.bubbles and v.bubbles[-1][1]):continue
                    rect=v.viewport().rect()
                    frame=v.bubbles[-1][0]
                    cur=frame.firstCursorPosition()
                    if not rect.intersects(v.cursorRect(cur)):continue
                    cur.setPosition(frame.lastPosition(),cur.MoveMode.KeepAnchor)
                    if rect.intersects(v.cursorRect(cur)) and expected in cur.selectedText() and seen is None:
                        seen=clock()-start
                pause(.1)
                response=w.history[-1][1] if w.history and w.history[-1][0]=='assistant' else ''
                disk=path.is_file() and path.read_text()==material and list(files.iterdir())==[path]
                stamp=next((x['at'] for x in trace.observations if x.get('kind')=='file_verified'),None)
                ok=bool(disk and not w.job and not job.error and not trace.calls and seen and expected in response
                        and (step!='write' or (stamp is not None and stamp<=trace.ttft<=seen))
                        and (step!='clarify' or (job.outcome=='waiting' and not trace.tools and material not in response)))
                log(kind='file_test',step=step,enter=start,seen=seen,verified=stamp,paint=trace.last_paint,
                    disk=disk,passed=ok,trace=trace.finish(job.outcome),response=response)
                assert ok,step
            return
        if mode=='picker':
            # Real UI profile changes without sending any user message.
            # Separate server loads and check the new process after every choice.
            assert i==2
            previous=None
            for n,idx in enumerate((2,0,1,2)):
                if not n:
                    stamp,job=boot,startup
                else:
                    pause(15)
                    while True:
                        m=w.engine.resources.load
                        if m.cpu_temp is not None and m.cpu_temp<60 and not m.pressure:break
                        if clock()-last>90:raise SystemExit(85)
                        pause(.4)
                    w.create()
                    item=w.model_picker.findData(models[idx])
                    assert item>0
                    w.model_picker.setCurrentIndex(item)
                    stamp=clock()
                    w.model_picker.activated.emit(item)
                    job=w.job
                    while w.job:pump()
                last=clock()
                e=w.engine
                assert w.model_picker.currentData()==e.model==e.proof['alias']==models[idx]
                assert e.process.poll() is None and (not previous or previous.poll() is not None)
                assert e.proof['confirmed'] and job.server_ready and not job.error
                log(kind='picker',profile=idx,sequence=n,seconds=last-stamp,
                    ready=job.server_ready-stamp,intervals=job.trace.intervals,proof=e.proof)
                previous=e.process
            return
        if i>=3:
            for sequence,n in enumerate((0,) if mode.endswith("single") else (0,1,0)):
                if sequence:
                    last=clock()
                    pause(15)
                    while True:
                        m=w.engine.resources.load
                        if m.cpu_temp is not None and m.cpu_temp<60 and not m.pressure:break
                        if clock()-last>90:raise SystemExit(85)
                        pause(.4)
                submitted=False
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
                submitted=True
                log(kind='attachment_enter',sequence=sequence,fixture=n)
                answer(i,'image'+str(n),'Реши пример на фото',str(38+n))
            return
        pause(delay)
        if mode!='only-stream':
            answer(i,'cold' if mode=='cold' else 'ready',*CASES[case])
        log(kind='prefix',detail=getattr(startup,'prefix',None),server_ready=getattr(startup,'server_ready',None))
        if mode=='short' or mode.endswith('-short'):
            w.create()
            answer(i,'second',*CASES[1])
        if mode.endswith('-three'):
            for j in (3,5):
                w.create()
                answer(i,'next-'+str(j),*CASES[j])
        if mode in ('stop','stream','sent','prefill','only-stream'):
            for stage in (['input','stream'] if mode=='stop' else [mode.removeprefix('only-')]):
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
                answer(i,stage,*CASES[case if mode=='only-stream' else 1],stop=stop)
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
        if i>=3:vlm_patch.stop()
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
