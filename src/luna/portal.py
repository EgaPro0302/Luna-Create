"""KDE Wayland screenshot helper. Runs under Fedora's system Python with Gio."""
import secrets
import sys
from gi.repository import Gio, GLib

SERVICE = 'org.freedesktop.portal.Desktop'
DESKTOP = '/org/freedesktop/portal/desktop'
REQUEST = 'org.freedesktop.portal.Request'


def screenshot():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION,None)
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
    try:
        options = dict(handle_token=GLib.Variant('s',token),interactive=GLib.Variant('b',True))
        handle, = bus.call_sync(SERVICE,DESKTOP,'org.freedesktop.portal.Screenshot','Screenshot',
                                GLib.Variant('(sa{sv})',('',options)),GLib.VariantType('(o)'),
                                Gio.DBusCallFlags.NONE,10000,None).unpack()
        GLib.timeout_add_seconds(90,loop.quit)
        loop.run()
        if not response:
            bus.call_sync(SERVICE,handle,REQUEST,'Close',None,None,Gio.DBusCallFlags.NONE,2000,None)
            raise TimeoutError
        status,results = response[0]
        if status:
            raise PermissionError
        file = Gio.File.new_for_uri(results['uri'])
        if not file.is_native() or not file.get_path():
            raise ValueError
        return file.get_path()
    finally:
        bus.signal_unsubscribe(subscription)


if __name__=='__main__':
    try:
        print(screenshot())
    except PermissionError:
        sys.exit(2)
    except Exception:
        sys.exit(1)
