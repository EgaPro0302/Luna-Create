from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier,Event
from unittest import TestCase
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import Engine,setup,ask


class Parallel22(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.e=Engine(self.root)
        self.addCleanup(self.e.close)
        setup(self.e,self.root)
        self.e.access.grant(self.root,['list','read'])
        folder=self.root/'PrivateExample'
        folder.mkdir()
        (folder/'main.py').write_text('if True print(1)')
        self.q='Открой проект PrivateExample в VS Code, параллельно найди документацию Go и объясни ошибку'

    def test_scope_and_stop(self):
        rendezvous=Barrier(2,timeout=4)
        from luna.pilot import Run
        call=Run.call
        def read(run,name,*args):
            if name=='read':
                rendezvous.wait()
            return call(run,name,*args)
        def search(engine,key,text,progress,cancel):
            rendezvous.wait()
            self.assertTrue(self.e.tasks.cancel('Поиск'))
            self.assertTrue(cancel())
            raise InterruptedError
        with patch.object(Run,'call',read),patch('luna.web.answer',side_effect=search) as network,patch(
                'PySide6.QtCore.QProcess.startDetached') as start:
            answer,_=ask(self.e,self.q)
            self.assertIn('main.py:1',answer)
            self.assertNotIn('PrivateExample',network.call_args.args[2])
            self.assertEqual(self.e.outcome,'partial')
            start.assert_not_called()
            self.assertIn('отмен',answer.casefold())

    def test_document(self):
        f=self.root/'private.txt'
        f.write_text('Ответ локально. Имя демонстрации Сапфир.')
        with patch('luna.web.answer',return_value='Нет связи') as web:
            out=[]
            self.e.answer([],'Прочитай вложения, параллельно найди документацию Python',
                          [str(f)],(1,False),out.append,Mock(),lambda:False)
            self.assertIn('Сапфир',''.join(out))
            self.assertEqual(web.call_args.args[2],'Найди документацию Python')
            self.assertNotIn('Сапфир',str(web.call_args))

    def test_untrusted(self):
        with patch('luna.web.answer') as web:
            answer,_=ask(self.e,self.q.replace('Go','моего проекта'))
            web.assert_not_called()
            self.assertIn('публичн',answer)
