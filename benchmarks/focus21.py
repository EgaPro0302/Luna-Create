import os,time
from concurrent.futures import ThreadPoolExecutor
from desktop_p0 import Engine,Path,ask,setup,tempfile
from PySide6.QtWidgets import QApplication,QLabel
app=QApplication([])
labels=[QLabel('Luna test A'),QLabel('Luna test B')]
for label in labels:
 label.resize(280,120);label.show()
 for _ in range(10):app.processEvents();time.sleep(.03)
with tempfile.TemporaryDirectory() as t:
 root=Path(t);e=Engine(root);setup(e,root)
 e.access.settings().setValue('control',True)
 wm=e.desktop.windows
 original=wm.list
 wm.list=lambda:[w for w in original() if w['pid']==os.getpid()]
 before=wm.active(wm.list())
 assert before and len(wm.list())==2
 def send(q):
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(ask,e,q)
        while not future.done():
            app.processEvents()
            time.sleep(.005)
        return future.result()
 send('альтабнись')
 assert wm.active(wm.list())['id']!=before['id']
 send('перейди обратно')
 assert wm.active(wm.list())['id']==before['id']
 print('KWin A → B → A confirmed')
 e.close()
