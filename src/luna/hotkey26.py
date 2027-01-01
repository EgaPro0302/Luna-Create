"""Optional KDE GlobalShortcuts portal session, owned by a single Qt process."""
import secrets
import sys
import time
from pathlib import Path

def start(parent):
    from PySide6.QtCore import QProcess
    if getattr(parent,'emergency_worker',None):
        return
    process=parent.emergency_worker=QProcess(parent)
    def read():
        while process.canReadLine():
            line=bytes(process.readLine()).strip()
            if line==b'stop':
                parent.emergency()
            elif line==b'ready':
                parent.notice.setText('Глобальная остановка подключена через KDE.')
            else:
                parent.notice.setText('KDE не выдал сочетание. В окне Luna доступно Ctrl+Shift+S.')
    process.readyReadStandardOutput.connect(read)
    process.finished.connect(lambda *_:setattr(parent,'emergency_worker',None))
    process.start('/usr/bin/python3',['-I',str(Path(__file__))])

def stop(parent):
    process=getattr(parent,'emergency_worker',None)
    if process:
        process.closeWriteChannel()
        if not process.waitForFinished(600):
            process.kill()
            process.waitForFinished(500)

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from portal import Gio,GLib,request,check,close,SERVICE,DESKTOP,SESSION
    iface='org.freedesktop.portal.GlobalShortcuts'
    bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
    session=None
    def receive(connection,sender,path,interface,signal,params):
        if params.unpack()[:2]==(session,'stop'):
            print('stop',flush=True)
    try:
        session=request(bus,'CreateSession','',(),interface=iface,
                        session_handle_token=GLib.Variant('s','s'+secrets.token_hex(12)))['session_handle']
        bus.signal_subscribe(SERVICE,iface,'Activated',DESKTOP,None,Gio.DBusSignalFlags.NONE,receive)
        props={'description':GLib.Variant('s','Остановить задачу Luna'),
               'preferred_trigger':GLib.Variant('s','CTRL+SHIFT+s')}
        result=request(bus,'BindShortcuts','oa(sa{sv})s',(session,[('stop',props)],''),interface=iface)
        if not any(k=='stop' and p.get('trigger_description') for k,p in result.get('shortcuts',())):
            raise PermissionError
        print('ready',flush=True)
        while True:
            check()
            time.sleep(.025)
    except InterruptedError:
        pass
    except Exception:
        print('unavailable',flush=True)
    finally:
        if session:
            close(bus,session,SESSION)
