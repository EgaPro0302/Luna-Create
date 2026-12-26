"""System Python worker. One portal session and PipeWire pipeline per connection."""
import json
import os
import secrets
import select
import sys
import time

import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gio, GLib, Gst

SERVICE = 'org.freedesktop.portal.Desktop'
DESKTOP = '/org/freedesktop/portal/desktop'
REQUEST = 'org.freedesktop.portal.Request'
SESSION = 'org.freedesktop.portal.Session'
CAST = 'org.freedesktop.portal.ScreenCast'


def send(**event):
    print(json.dumps(event), flush=True)


def check():
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)
    # The parent closes stdin on stop or exit, even on a crash.
    if select.select([sys.stdin], [], [], 0)[0]:
        commands = os.read(sys.stdin.fileno(),4096)
        if not commands:
            raise InterruptedError
        return commands
    return b''


def close(bus, path, interface):
    try:
        bus.call_sync(SERVICE, path, interface, 'Close', None, None,
                      Gio.DBusCallFlags.NONE, 1500, None)
    except GLib.Error:
        pass


def request(bus, method, signature, args, interface=CAST, **options):
    token = 'luna'+secrets.token_hex(12)
    sender = bus.get_unique_name()[1:].replace('.', '_')
    handle = f'{DESKTOP}/request/{sender}/{token}'
    response = []

    def received(connection, sender, path, interface, signal, parameters):
        if path == handle:
            response.append(parameters.unpack())

    subscription = bus.signal_subscribe(SERVICE, REQUEST, 'Response', None, None,
                                        Gio.DBusSignalFlags.NONE, received)
    try:
        options['handle_token'] = GLib.Variant('s', token)
        params = GLib.Variant('('+signature+'a{sv})', (*args, options))
        handle, = bus.call_sync(SERVICE, DESKTOP, interface, method, params, GLib.VariantType('(o)'),
                                Gio.DBusCallFlags.NONE, 10000, None).unpack()
        deadline = time.monotonic()+90
        while not response:
            check()
            if time.monotonic() > deadline:
                raise TimeoutError
            time.sleep(.025)
        status, results = response[0]
        if status == 1:
            raise PermissionError
        if status:
            raise RuntimeError(method)
        return results
    finally:
        bus.signal_unsubscribe(subscription)
        if not response:
            close(bus, handle, REQUEST)


def stream(fd, node, fps, width, closed):
    pipeline = Gst.parse_launch(
        f'pipewiresrc fd={fd} path={node} keepalive-time=500 ! video/x-raw,pixel-aspect-ratio=1/1 ! '
        'videoscale name=scale ! videoconvert ! '
        f'video/x-raw,format=RGB,width=(int)[1,{width}],height=(int)[1,{width*3//4}],pixel-aspect-ratio=1/1 ! '
        'pngenc compression-level=1 ! appsink name=frame sync=false max-buffers=1 drop=true')
    # Desktop streams can have irregular timestamps and a nominal rate of 0/1.
    # Throttle before scaling and encoding using the local monotonic clock.
    next_frame = 0.0
    samples = {}
    interval = 1/fps
    previous = None
    quiet = 0
    pressure = False
    requested_until = time.monotonic()+1
    quiet_until = 0

    def throttle(pad, info):
        nonlocal next_frame
        now = time.monotonic()
        if now < next_frame:
            return Gst.PadProbeReturn.DROP
        next_frame = now+interval
        if len(samples)>32:
            samples.clear()
        samples[info.get_buffer().pts] = now
        return Gst.PadProbeReturn.OK

    pad = pipeline.get_by_name('scale').get_static_pad('sink')
    probe = pad.add_probe(Gst.PadProbeType.BUFFER, throttle)
    sink = pipeline.get_by_name('frame')
    messages = pipeline.get_bus()
    try:
        pipeline.set_state(Gst.State.PLAYING)
        deadline = time.monotonic()+12
        while True:
            commands = check()
            for command in commands:
                if command == ord('!'):
                    requested_until = time.monotonic()+.6
                    next_frame = 0
                elif command == ord('q'):
                    quiet_until = time.monotonic()+3
                else:
                    pressure = command==ord('-')
            if closed or messages.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS):
                raise RuntimeError('Disconnected')
            sample = sink.emit('try-pull-sample', Gst.SECOND//10)
            if sample is None:
                if time.monotonic() > deadline:
                    raise TimeoutError
                continue
            deadline = time.monotonic()+5
            buf = sample.get_buffer()
            sampled = samples.pop(buf.pts,None)
            if sampled is None:
                continue
            size = buf.get_size()
            data = buf.extract_dup(0, size)
            if previous==data:
                quiet += 1
                send(same=True,sampled=sampled)
            else:
                quiet = 0
                previous = data
                send(size=size,sampled=sampled)
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
            if time.monotonic()<requested_until:
                interval = 1/fps
            else:
                idle = time.monotonic()>requested_until+2
                reduce = quiet>=3 or pressure or time.monotonic()<quiet_until
                interval = max(1/fps, 1.5 if reduce else float(idle))
    finally:
        pipeline.set_state(Gst.State.NULL)
        pad.remove_probe(probe)


def run(remember, restore, fps, width, source=1):
    Gst.init(None)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    version, = bus.call_sync(SERVICE, DESKTOP, 'org.freedesktop.DBus.Properties', 'Get',
                             GLib.Variant('(ss)', (CAST, 'version')), None, Gio.DBusCallFlags.NONE, 5000, None).unpack()
    session = request(bus, 'CreateSession', '', (),
                      session_handle_token=GLib.Variant('s', 's'+secrets.token_hex(12)))['session_handle']
    closed = []
    sub = bus.signal_subscribe(SERVICE, SESSION, 'Closed', session, None,
                               Gio.DBusSignalFlags.NONE, lambda *_: closed.append(True))
    try:
        options = {'types': GLib.Variant('u', source)}
        if remember and version >= 4:
            options['persist_mode'] = GLib.Variant('u', 2)
            if restore:
                options['restore_token'] = GLib.Variant('s', restore)
        send(waiting=True)
        request(bus, 'SelectSources', 'o', (session,), **options)
        result = request(bus, 'Start', 'os', (session, ''))
        node = int(result['streams'][0][0])
        meta = result['streams'][0][1]
        send(token=result.get('restore_token', ''), persistent=remember and version >= 4,
             source=meta.get('source_type', 0), position=meta.get('position'), size_hint=meta.get('size'))
        reply, fds = bus.call_with_unix_fd_list_sync(SERVICE, DESKTOP, CAST, 'OpenPipeWireRemote',
                          GLib.Variant('(oa{sv})', (session, {})), None, Gio.DBusCallFlags.NONE, 8000, None, None)
        fd = fds.get(reply.unpack()[0])
        try:
            stream(fd, node, fps, width, closed)
        finally:
            os.close(fd)
    finally:
        bus.signal_unsubscribe(sub)
        close(bus, session, SESSION)


REMOTE = 'org.freedesktop.portal.RemoteDesktop'


def remote(action,target=None):
    """One visible, portal-authorized action. No text, buttons or arbitrary key codes."""
    moves = {'left':(-60,0), 'right':(60,0), 'up':(0,-60), 'down':(0,60)}
    if action not in (*moves, 'alt-tab', 'alt-shift-tab') and not (action=='previous-tab' and target):
        raise ValueError
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    session = request(bus, 'CreateSession', '', (), interface=REMOTE,
                      session_handle_token=GLib.Variant('s','s'+secrets.token_hex(12)))['session_handle']
    device = 2 if action in moves else 1
    try:
        request(bus, 'SelectDevices', 'o', (session,), interface=REMOTE, types=GLib.Variant('u', device))
        result = request(bus, 'Start', 'os', (session, ''), interface=REMOTE)
        if not result.get('devices', 0) & device:
            raise PermissionError

        def notify(method, signature, *args):
            bus.call_sync(SERVICE, DESKTOP, REMOTE, method,
                          GLib.Variant('(oa{sv}'+signature+')', (session, {}, *args)),
                          None, Gio.DBusCallFlags.NONE, 1500, None)

        check()
        if action in moves:
            notify('NotifyPointerMotion', 'dd', *moves[action])
        else:
            if action=='previous-tab' or action.startswith('alt'):
                # The portal may have changed focus during consent.
                import subprocess
                from pathlib import Path
                response = subprocess.check_output(['/usr/bin/python3','-I',str(Path(__file__).with_name('kwin.py'))],timeout=5)
                if not target or not any(w['active'] and w['id']==target and
                         (action!='previous-tab' or w['resource'].casefold() in ('firefox','chromium','google-chrome'))
                         for w in json.loads(response)):
                    raise PermissionError
            if action=='previous-tab':
                keys = [29,104]
            else:
                keys = [56, 15] if action=='alt-tab' else [56, 42, 15]
            held = []
            try:
                for code in keys:
                    check()
                    notify('NotifyKeyboardKeycode', 'iu', code, 1)
                    held.append(code)
                    time.sleep(.04)
            finally:
                for code in reversed(held):
                    notify('NotifyKeyboardKeycode', 'iu', code, 0)
        time.sleep(.1)
    finally:
        close(bus, session, SESSION)


if __name__ == '__main__':
    try:
        if len(sys.argv) in (2,3):
            remote(*sys.argv[1:])
            send(done=True)
        else:
            run(**json.loads(sys.stdin.readline()))
    except InterruptedError:
        pass
    except PermissionError:
        send(error='Доступ отклонён в KDE.')
    except TimeoutError:
        send(error='Истекло время ожидания KDE или кадра PipeWire.')
    except Exception:
        send(error='RemoteDesktop недоступен в KDE.' if len(sys.argv)==2 else 'Соединение с экраном потеряно. Проверь KDE, PipeWire и GStreamer.')
