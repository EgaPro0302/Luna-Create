"""Read-only Fedora probe. Never print labels, device IDs or private paths."""
from collections import Counter
import subprocess
import gi
gi.require_version('Atspi','2.0')
from gi.repository import Atspi
for service,path in [('org.kde.KWin','/KWin'),('org.kde.plasmashell','/PlasmaShell')]:
    rows=subprocess.check_output(['busctl','--user','introspect',service,path],text=True,timeout=5)
    print(service,[x.split()[0] for x in rows.splitlines() if x.startswith('.') and
                   any(k in x.lower() for k in ('desktop','folder','icon','grid'))])
desktop=Atspi.get_desktop(0)
apps=[app for app in desktop if 'plasma' in (app.get_name() or '').lower()]
print('AT-SPI Plasma',len(apps))
roles=Counter()
queue=list(apps)
for i in range(1500):
    if not queue:break
    node=queue.pop()
    roles[node.get_role_name()]+=1
    queue.extend(list(node)[:512])
print(roles)
