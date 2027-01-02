"""On-demand KWin scripting bridge. No installed scripts, shortcuts or journal output."""
import json
from pathlib import Path
import re
import secrets
import sys
from tempfile import TemporaryDirectory

from gi.repository import Gio, GLib

KWIN = 'org.kde.KWin'
SCRIPTING = 'org.kde.kwin.Scripting'
BRIDGE = 'org.luna.WindowSnapshot'
JS = """
const windows = workspace.windowList().filter(w => (w.normalWindow || w.dialog) && !w.skipTaskbar);
function available(w) {
    return !w.skipSwitcher &&
        (!w.desktops.length || w.desktops.includes(workspace.currentDesktop)) &&
        (!w.activities.length || w.activities.includes(workspace.currentActivity));
}
function eligible(w) { return !w.minimized && available(w); }
const target = windows.find(w => String(w.internalId) === TARGET);
const guard = GUARD;
if (guard) {
    const activeId = workspace.activeWindow ? String(workspace.activeWindow.internalId) : "";
    if (target && target.pid === guard.pid && available(target) && activeId === guard.before) {
        if (guard.action === "minimize") {
            if (target.minimizable) target.minimized = true;
        } else if (guard.action === "maximize") {
            if (target.maximizable) {
                target.minimized = false;
                target.setMaximize(true, true);
                workspace.activeWindow = target;
            }
        } else {
            if (guard.action === "restore") target.minimized = false;
            if (eligible(target)) workspace.activeWindow = target;
        }
    }
} else if (target && CLOSE_PID === null) workspace.activeWindow = target;
else if (target && target.pid === CLOSE_PID && target.closeable) target.closeWindow();
const items = windows.map(w => ({
    id: String(w.internalId), title: String(w.caption).slice(0, 300),
    app: String(w.desktopFileName || w.resourceClass), resource: String(w.resourceClass),
    cursor: POINTER ? [workspace.cursorPos.x, workspace.cursorPos.y] : undefined,
    stack: w.stackingOrder, eligible: eligible(w), active: w === workspace.activeWindow, minimized: w.minimized,
    fullscreen: w.fullScreen, maximized: w.maximizeMode === 3, output: w.output ? w.output.name : '',
    rect: [w.frameGeometry.x, w.frameGeometry.y, w.frameGeometry.width, w.frameGeometry.height],
    cx: w.frameGeometry.x + w.frameGeometry.width/2, cy: w.frameGeometry.y + w.frameGeometry.height/2, pid: w.pid
}));
callDBus(DEST, "/Luna", "org.luna.WindowSnapshot", "Receive", JSON.stringify(items));
"""


WATCH = """
function report(w) {
    if (!w) return;
    const valid = w.normalWindow && !w.skipTaskbar && !w.skipSwitcher;
    const meta = valid ? [String(w.internalId), w.pid] : ["", 0];
    callDBus(DEST, "/Luna", "org.luna.WindowSnapshot", "Receive", JSON.stringify(meta));
}
workspace.windowActivated.connect(report);
report(workspace.activeWindow);
"""


def snapshot(target, watch=False):
    close_pid = None
    guard = None
    desktop = isinstance(target,dict) and 'desktop' in target
    pointer=target=={'pointer':True}
    if pointer:
        target=''
    elif desktop:
        showing,target = target['desktop'],''
    elif isinstance(target,dict) and 'focus' in target:
        action=target.get('action','focus')
        if action not in ('focus','restore','maximize','minimize') or type(target['pid'])!=int or target['pid']<=0:
            raise ValueError('Invalid window operation')
        guard = dict(pid=target['pid'],before=target['before'],action=action)
        target = target['focus']
    elif isinstance(target,dict):
        close_pid,target = target['pid'],target['close']
        if type(close_pid)!=int or close_pid<=0 or not target:
            raise ValueError('Invalid close target')
    if target and not re.fullmatch(r'\{?[0-9a-fA-F-]{36}\}?', target):
        raise ValueError('Invalid KWin id')
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    result = []

    def call(path, interface, method, signature=None, args=()):
        params = GLib.Variant(signature, args) if signature else None
        return bus.call_sync(KWIN, path, interface, method, params, None,
                             Gio.DBusCallFlags.NONE, 2500, None)

    def state():
        return call('/KWin','org.freedesktop.DBus.Properties','Get','(ss)',(KWIN,'showingDesktop')).unpack()[0]

    if desktop:
        current = state()
        if showing is None or current == showing:
            return json.dumps(current)
        if type(showing) is not bool:
            raise ValueError('Invalid desktop state')

    owner, = bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus',
                           'GetNameOwner',GLib.Variant('(s)',(KWIN,)),None,Gio.DBusCallFlags.NONE,2000,None).unpack()

    def receive(connection, sender, path, interface, method, params, invocation):
        if sender == owner and watch:
            print(params.unpack()[0],flush=True)
        elif sender == owner:
            result.append(params.unpack()[0])
            loop.quit()
        invocation.return_value(None)

    xml = f'<node><interface name="{BRIDGE}"><method name="Receive"><arg type="s" direction="in"/></method></interface></node>'
    interface = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
    registration = bus.register_object('/Luna', interface, receive, None, None)
    name = 'luna-'+secrets.token_hex(12)
    with TemporaryDirectory(prefix='luna-kwin-') as directory:
        script = Path(directory)/'main.js'
        if watch:
            source = WATCH
        elif desktop:
            source = ('workspace.slotToggleShowDesktop();'
                      'callDBus(DEST, "/Luna", "org.luna.WindowSnapshot", "Receive", "done");')
        else:
            source = (JS.replace('POINTER',json.dumps(pointer)).replace('GUARD',json.dumps(guard)).replace('CLOSE_PID',json.dumps(close_pid))
                      .replace('TARGET',json.dumps(target)))
        script.write_text(source.replace('DEST',json.dumps(bus.get_unique_name())))
        number, = call('/Scripting', SCRIPTING, 'loadScript', '(ss)', (str(script), name)).unpack()
        if number < 0:
            raise RuntimeError('KWin refused script')
        try:
            call('/Scripting/Script'+str(number), 'org.kde.kwin.Script', 'run')
            if watch:
                GLib.io_add_watch(sys.stdin,GLib.IO_IN | GLib.IO_HUP,lambda *_:loop.quit() or False)
                loop.run()
                return
            timer = GLib.timeout_add(2000, loop.quit)
            loop.run()
            if not result:
                raise TimeoutError('KWin did not return window metadata')
            GLib.source_remove(timer)
            return json.dumps(state()) if desktop else result[0]
        finally:
            call('/Scripting', SCRIPTING, 'unloadScript', '(s)', (name,))
            bus.unregister_object(registration)


if __name__ == '__main__':
    if sys.argv[1:]==['--watch']:
        snapshot('',True)
    elif sys.argv[1:]==['--worker']:
        for line in sys.stdin:
            print(snapshot(json.loads(line)),flush=True)
    else:
        print(snapshot(sys.argv[1] if len(sys.argv)>1 else ''))
