"""Run with PYTHONPATH=src against either checkout. Only synthetic data."""
from pathlib import Path
import random, resource, tempfile, time
from unittest.mock import Mock, patch
from luna.access import Access
from luna.engine import Engine
from luna.desktop import DesktopAgent, route
from luna.vision import screen_intent

FILES = ('item1.txt','item2.PDF','item3.TXT','item4.pdf.exe','item5.md','item6.zip',
         'item7 — отчёт.pdf','item8.txt','item9.png','item10.txt','item11.PdF','item12.go')
QUESTIONS = ('какие приложения ты видишь на рабочем столе, назови только pdf файлы',
             'сколько всего у меня txt файлов на рабочем столе',
             'назови седьмой файл по счету на рабочем столе',
             'назови седьмой файл по имени на рабочем столе')
def populate(root,seed=0):
    names=list(FILES)
    random.Random(seed).shuffle(names)
    for name in names:
        (root/name).touch()
    for name in ('item0.txt','item5.pdf','Archive'):
        (root/name).mkdir()
    for name in ('extra.TXT','extra.pdf'):
        (root/'Archive'/name).touch()

def setup(e,root):
    e.tool_root=str(root)
    e.access=Access(e.folder)
    e.access.grant(root,['list'])
    e.approve=Mock(return_value=False)
    e.desktop=DesktopAgent(e)
    e.desktop.inventory.root=root
    e.start=Mock(side_effect=AssertionError('model'))

def ask(e,q,chat=1,cancel=lambda:False,history=()):
    out=[]
    source=e.answer(list(history),q,[],(chat,False),out.append,Mock(),cancel)
    return ''.join(out),source

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp, patch('luna.vision.screen_answer',side_effect=AssertionError('screen')):
        e=Engine(Path(tmp))
        root=Path(tmp)/'Рабочий стол'
        root.mkdir()
        setup(e,root)
        populate(root)
        for i in range(5001):
            (root/'Archive'/str(i)).touch()
        for q in QUESTIONS:
            try:
                print(route(q),screen_intent(q),ask(e,q),getattr(e.desktop.inventory,'trace',{}))
            except AssertionError as exc:
                print(route(q),screen_intent(q),exc)
        for i in range(1985):
            (root/f'z{i}').touch()
        for q,expected in zip(QUESTIONS,('\n'.join(FILES[i] for i in (1,6,10)),'4','Считать по имени? По расположению значков пока определить не могу.',FILES[6])):
            times=[]
            cpu=time.process_time()
            ok=0
            for _ in range(50):
                start=time.perf_counter()
                try:
                    ok+=ask(e,q,chat=2)[0]==expected
                except AssertionError:
                    pass
                times.append(1000*(time.perf_counter()-start))
            print(ok,*(round(sorted(times)[i],3) for i in (24,47)),round((time.process_time()-cpu)*20,3),resource.getrusage(0).ru_maxrss)
        e.close()
