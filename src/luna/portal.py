"""Single requested frame, via ScreenCast and the portal-issued PipeWire fd."""
import os
import secrets
import sys
import gi
from gi.repository import Gio, GLib

SERVICE = 'org.freedesktop.portal.Desktop'
DESKTOP = '/org/freedesktop/portal/desktop'
REQUEST = 'org.freedesktop.portal.Request'
CAST = 'org.freedesktop.portal.ScreenCast'


def request(bus, method, signature, args, **options):
    loop = GLib.MainLoop()
    token = 'luna'+secrets.token_hex(12)
    sender = bus.get_unique_name()[1:].replace('.','_')
    handle = f'{DESKTOP}/request/{sender}/{token}'
    response = []

    def received(connection, sender, path, interface, signal, parameters):
        if path==handle:
            response.append(parameters.unpack())
            loop.quit()

    subscription = bus.signal_subscribe(SERVICE,REQUEST,'Response',None,None,
                                        Gio.DBusSignalFlags.NONE,received)
    timer = GLib.timeout_add_seconds(90,loop.quit)
    try:
        options['handle_token'] = GLib.Variant('s',token)
        params = GLib.Variant('('+signature+'a{sv})',(*args,options))
        handle, = bus.call_sync(SERVICE,DESKTOP,CAST,method,params,GLib.VariantType('(o)'),
                                Gio.DBusCallFlags.NONE,10000,None).unpack()
        loop.run()
        if not response:
            raise TimeoutError
        status,results = response[0]
        if status==1:
            raise PermissionError
        if status:
            raise RuntimeError(method)
        return results
    finally:
        if response:
            GLib.source_remove(timer)
        bus.signal_unsubscribe(subscription)


def frame(restore, remember):
    gi.require_version('Gst','1.0')
    from gi.repository import Gst
    Gst.init(None)
    if not all(Gst.ElementFactory.find(x) for x in ('pipewiresrc','videoconvert','pngenc','appsink')):
        raise RuntimeError('Missing GStreamer elements')
    bus = Gio.bus_get_sync(Gio.BusType.SESSION,None)
    version, = bus.call_sync(SERVICE,DESKTOP,'org.freedesktop.DBus.Properties','Get',
                             GLib.Variant('(ss)',(CAST,'version')),None,Gio.DBusCallFlags.NONE,5000,None).unpack()
    session = request(bus,'CreateSession','',(),session_handle_token=GLib.Variant('s','s'+secrets.token_hex(12)))['session_handle']
    try:
        options = {'types':GLib.Variant('u',3)}
        if remember and version>=4:
            options['persist_mode'] = GLib.Variant('u',2)
            if restore:
                options['restore_token'] = GLib.Variant('s',restore)
        request(bus,'SelectSources','o',(session,),**options)
        result = request(bus,'Start','os',(session,''))
        node = int(result['streams'][0][0])
        reply,fds = bus.call_with_unix_fd_list_sync(SERVICE,DESKTOP,CAST,'OpenPipeWireRemote',
                          GLib.Variant('(oa{sv})',(session,{})),None,Gio.DBusCallFlags.NONE,8000,None,None)
        fd = fds.get(reply.unpack()[0])
        pipeline = Gst.parse_launch(f'pipewiresrc fd={fd} path={node} always-copy=true ! videoconvert ! video/x-raw,format=RGB ! pngenc snapshot=true ! appsink name=frame sync=false max-buffers=1')
        try:
            pipeline.set_state(Gst.State.PLAYING)
            sample = pipeline.get_by_name('frame').emit('try-pull-sample',12*Gst.SECOND)
            if sample is None:
                raise RuntimeError('No PipeWire frame')
            buf = sample.get_buffer()
            return result.get('restore_token',''),buf.extract_dup(0,buf.get_size())
        finally:
            pipeline.set_state(Gst.State.NULL)
    finally:
        bus.call_sync(SERVICE,session,'org.freedesktop.portal.Session','Close',None,None,Gio.DBusCallFlags.NONE,3000,None)


if __name__=='__main__':
    try:
        token,data = frame(sys.stdin.readline().strip(),'--remember' in sys.argv)
        sys.stdout.buffer.write(token.encode()+b'\n'+data)
    except PermissionError:
        sys.exit(2)
    except Exception as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(1)
