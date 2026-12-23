"""Real chat under a long history. No live grants outside the temporary root."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from luna.access import Access
from luna.engine import Engine
from luna.storage import database
from luna.desktop import DesktopAgent
from luna.qwen35 import PROFILE

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    database(root).close()
    d=root/'Desktop'
    d.mkdir()
    engine=Engine(root,model=PROFILE)
    engine.access=Access(root)
    engine.access.grant(d)
    engine.tool_root=str(d)
    engine.desktop=DesktopAgent(engine)
    engine.desktop.inventory.root=d
    engine.approve=lambda *_:False
    history=[('user','Расскажи подробно о природе '+str(i),'' ) if i%2==0 else
             ('assistant','Леса и горы. '*75,'') for i in range(40)]
    def ask(q):
        out=[]
        engine.answer(history,q,[],(1,False),out.append,lambda _:None,lambda:False)
        return ''.join(out)
    try:
        assert ask('Назови столицу Италии одним словом.').lower()=='рим'
        print('long history OK',flush=True)
        with patch('luna.cards.QProcess.startDetached') as launch:
            text='Проверка «Юникод» 👋\n'+'Заметка о погоде. '*48
            ask('Создай файл Север 8.txt и запиши туда «'+text+'», но пока не открывай.')
            assert (d/'Север 8.txt').read_text()==text
            assert ask('Не открывай, просто назови')=='Север 8.txt'
            assert ask('Как открыть файл?')
            launch.assert_not_called()
            print('literal, trailing restriction and no launch OK',flush=True)
        p=d/'note.txt'
        p.write_text('Превет, Елена! У нас 42 книги.')
        ask('Найди note.txt, прочитай его, исправь ошибки и сохрани результат')
        print('correction',repr(p.read_text()),flush=True)
        assert p.read_text()=='Привет, Елена! У нас 42 книги.'
    finally:
        engine.close()
