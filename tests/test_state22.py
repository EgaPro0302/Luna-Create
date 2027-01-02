from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import Engine,setup,ask,populate,FILES
from luna.task_state import Checkpoint


class State22(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'desk'
        self.root.mkdir()
        self.e=Engine(self.root.parent)
        self.addCleanup(self.e.close)
        setup(self.e,self.root)
        populate(self.root)

    def test_details(self):
        state=Checkpoint(self.e,4,'effect')
        state.start('read')
        for field in ('chat_id','workspace','request_id','constraints','source_revision','expected','result_set_id'):
            self.assertIn(field,state.data)
        self.assertEqual(state.data['chat_id'],4)
        self.assertNotEqual(state.begin('read',False)['operation_id'],state.begin('read',False)['operation_id'])

    def test_clarify(self):
        for i,q in enumerate(('да','по имени','да, по имени'),1):
            ask(self.e,'Какой седьмой файл на моём рабочем столе?',i)
            ask(self.e,'Какой по расположению седьмой файл?',i)
            self.assertEqual(ask(self.e,q,i,history=[('assistant','Иной ответ','')])[0],FILES[6])

    def test_changed(self):
        ask(self.e,'Какой третий файл на рабочем столе?')
        (self.root/'a.txt').touch()
        self.assertIn('изменил',ask(self.e,'по имени')[0])

    def test_topic(self):
        self.e.desktop.controller.launch=Mock(return_value='OK')
        ask(self.e,'Запусти VS Code, потом в браузере найди пять источников по теме и открой второй')
        with patch('luna.web.answer',return_value='OK') as web:
            text,_=ask(self.e,'Тема: биология',history=[('assistant','Иная формулировка','')])
        self.assertIn('биология',web.call_args.args[2])
        self.assertIn('изучи пять',web.call_args.args[2])

    def test_preview_confirmation(self):
        for i in range(40):
            (self.root/f'z{i}.pdf').touch()
        ask(self.e,'Назови файлы на рабочем столе')
        with self.assertRaisesRegex(ValueError,'полн'):
            ask(self.e,'Седьмой из них')
        self.assertEqual(ask(self.e,'Да')[0],FILES[6])
        # A visible rank binds to the displayed file, not to the current
        # directory order. A changed target must still invalidate its receipt.
        (self.root/'item0.py').touch()
        self.assertEqual(ask(self.e,'Второй из них')[0],FILES[1])
        (self.root/FILES[1]).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'изменил'):
            ask(self.e,'Второй из них')
