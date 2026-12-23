"""Repeatable Fedora benchmark. No personal data, optional KWin metadata only."""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch
from PySide6.QtCore import QBuffer,QIODevice
from PySide6.QtGui import QImage
from luna.engine import Engine
from luna.access import Access
from luna.inventory import DesktopInventory
from luna.windows import WindowManager
from luna.storage import database
from luna.memory import recall
from luna.context import build
from luna.documents import ranked
from luna.file_tools import execute
from luna.vision import NAME,verify,encode,VisionEngine

clock = time.perf_counter
def pids():
    children = set()
    for f in Path('/proc/self/task').glob('*/children'):
        try:
            children.update(f.read_text().split())
        except OSError:
            pass
    return children


def cpu():
    # getrusage(CHILDREN) counts completed helpers. Add live servers and bridges.
    total = sum(r.ru_utime+r.ru_stime for r in (resource.getrusage(0),resource.getrusage(-1)))
    for pid in pids():
        try:
            fields = Path('/proc',pid,'stat').read_text().rsplit(')',1)[-1].split()
            total += sum(map(int,fields[11:13]))/os.sysconf('SC_CLK_TCK')
        except OSError:
            pass
    return total


def measure(name,fn,n=1):
    stop = threading.Event()
    peak = [0]
    def sample():
        while True:
            rss = 0
            for pid in ['self',*pids()]:
                try:
                    rss += int(Path('/proc',pid,'statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')
                except (OSError,IndexError):
                    pass
            peak[0] = max(peak[0],rss)
            if stop.wait(.04):
                break
    thread = threading.Thread(target=sample)
    thread.start()
    start = clock()
    used = cpu()
    try:
        for _ in range(n):
            result = fn()
    finally:
        elapsed = clock()-start
        used = cpu()-used
        stop.set()
        thread.join()
    record = dict(case=name,n=n,ms=round(1000*elapsed/n,3),rss_mib=round(peak[0]/2**20,1),
                  cpu_pct=round(100*used/elapsed,1))
    if isinstance(result,dict):
        record.update(result)
    print(json.dumps(record,ensure_ascii=False),flush=True)


def raw(e):
    with e.client() as c:
        data = dict(model=e.model,messages=[dict(role='user',content='Дано. '*200+'Продолжи перечисление чисел от 1 до 200.')],
                    stream=True,temperature=0,max_tokens=48,seed=42)
        start = clock()
        first = None
        stats = {}
        with c.stream('POST','/v1/chat/completions',json=data) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith('data: {'):
                    continue
                item = json.loads(line[5:])
                if item['choices'][0]['delta'].get('content') and first is None:
                    first = clock()
                stats = item.get('timings',stats)
        return dict(ttft_ms=round((first-start)*1000),tps=round(stats.get('predicted_per_second',47/(clock()-first)),2))


def tune(root):
    launch = subprocess.Popen
    for threads,flags in [(6,[]),(4,[]),(8,[]),(6,['-fa','on','-b','512','-ub','256']),
                          (6,['-fa','off','-b','512','-ub','256']),(6,['--poll','0','--no-warmup'])]:
        e = Engine(root)
        e.threads = threads
        try:
            with patch('subprocess.Popen',lambda cmd,**kw:launch(cmd+flags,**kw)):
                measure('load '+str(threads)+' '+' '.join(flags),e.start)
            measure('decode',lambda:raw(e))
        finally:
            e.close()
        time.sleep(1)


def bench(root,kwin):
    db = database(root)
    db.execute("INSERT INTO chats VALUES(1,'bench','')")
    db.commit()
    folder = root/'Desktop'
    folder.mkdir()
    e = Engine(root)
    e.access = Access(root)
    e.access.grant(folder,['list','read'])
    e.tool_root = str(folder)
    e.approve = lambda *_:False
    inv = DesktopInventory(e)
    inv.root = folder
    for i in range(1800):
        (folder/f'data-{i}.txt').write_text(f'query {i}')
    doc = folder/'guide.md'
    doc.write_text('Запись о проекте ORION 100.\n'*15000)
    cache = root/'documents.sqlite3'
    try:
        measure('inventory',lambda:inv.list('Какие файлы на рабочем столе?',lambda:False),50)
        measure('search',lambda:inv.list('Найди файл data-1701',lambda:False),15)
        measure('read',lambda:execute(folder,'read_file','guide.md','',lambda *_:True),80)
        measure('document-index',lambda:ranked(doc,'ORION 100',cache))
        measure('document-hit',lambda:ranked(doc,'ORION 100',cache),10)
        if kwin:
            wm = WindowManager()
            measure('kwin',wm.list,10)
            if hasattr(wm,'close'):
                wm.close()
        measure('text-start',e.start)
        def ask():
            tokens = []
            start = clock()
            e.answer([],'Сколько будет два плюс два? Ответь только числом.',[],(1,False),
                     lambda s:tokens.append((clock(),s)),lambda _:None,lambda:False)
            return dict(ttft_ms=round(1000*(tokens[0][0]-start)),correct='4' in ''.join(s for _,s in tokens))
        measure('auto',ask)
        measure('auto-repeat',ask)
        with e.client() as c:
            history = []
            for i in range(20):
                history.extend([('user','Вопрос '+str(i),''),('assistant','Ответ на вопрос. '*10,'')])
            measure('context-40',lambda:build(c,8192,history,'Что дальше?',[],[],lambda:False),3)
        measure('decode',lambda:raw(e))
        e.stop()
        db.execute("INSERT INTO chats VALUES(2,'history','')")
        db.executemany("INSERT INTO messages(chat,role,body,source) VALUES(2,'user',?,'')",
                       [(f'В проекте {i} используются документы',) for i in range(3000)])
        db.commit()
        measure('memory-first',lambda:recall(root/'history.sqlite3',1,'проект'))
        measure('memory',lambda:recall(root/'history.sqlite3',1,'проект'),5)
        img = QImage(1024,576,QImage.Format_RGB32)
        img.fill('red')
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        img.save(b,'PNG')
        frame = bytes(b.data())
        measure('png',lambda:encode(frame),20)
        measure('verify-vl',lambda:verify(lambda:False))
        v = e.vision = Engine(limit=4096,model=NAME)
        measure('vision-start',v.start)
        from luna.capture import ScreenCaptureManager
        e.screen = ScreenCaptureManager(e.access)
        vision = VisionEngine(e)
        def vl():
            answer = vision.analyze(frame,'Назови цвет одним словом.',lambda *_:None,lambda:False)
            return dict(correct='красн' in answer.casefold())
        measure('vision',vl)
        measure('vision-repeat',vl)
    finally:
        db.close()
        e.close()


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--tune',action='store_true')
    p.add_argument('--kwin',action='store_true')
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.tune:
            tune(Path(tmp))
        else:
            bench(Path(tmp),args.kwin)
