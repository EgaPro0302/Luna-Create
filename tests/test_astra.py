from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from benchmarks.desktop_p0 import Engine,setup,ask,populate
from luna.executive import interpret
from luna.task_state import Checkpoint


class CoreTest(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=Path(tmp.name)
        self.e=Engine(p)
        self.addCleanup(self.e.close)
        self.root=p/'desk'
        self.root.mkdir()
        setup(self.e,self.root)
        self.c=self.e.desktop.controller

    def test_identity(self):
        self.assertIn('Luna',ask(self.e,'Привет! Как тебя зовут?')[0])
        self.assertIn('уточнить',ask(self.e,'А какая именно?',2)[0])
        self.assertIn('не загружена',ask(self.e,'А какая именно?',history=[('assistant','Я Luna','Личность')])[0])

    def test_kde(self):
        self.c.windows.show_desktop=Mock(return_value=True)
        self.e.approve.return_value=True
        for q in ['Покажи рабочий стол','Нажми Alt Tab на рабочий стол','Альтабнись на рабочий стол']:
            self.assertIn('показан',ask(self.e,q)[0])
        for q in ['Как это сделать?', 'Не делай этого']:
            ask(self.e,q)
        self.assertEqual(self.c.windows.show_desktop.call_count,6)

    def test_pair(self):
        self.c.launch=Mock(return_value='подтверждено')
        ask(self.e,'Лун, запусти мне фаер фокс и вижуал студио код')
        self.assertEqual([x.args[0] for x in self.c.launch.call_args_list],['firefox','code'])
        self.assertEqual(len(Checkpoint(self.e,1,'astra').data['steps']),2)
        self.e.access.settings().setValue('preset','deny')
        with self.assertRaises(ValueError):
            ask(self.e,'Открой VS Code и Firefox')
        self.assertEqual(self.c.launch.call_count,2)

    def test_inventory(self):
        populate(self.root)
        for q,expected in [('Сколько всего txt?', '4'),('Назови только PDF','item2.PDF\nitem7 — отчёт.pdf\nitem11.PdF'),
                           ('назови второй PDF','item7 — отчёт.pdf'),('Сколько PDF с подпапками?','4'),
                           ('Сколько txt с подпапками?','5'),('Назови седьмой файл по имени на рабочем столе','item7 — отчёт.pdf')]:
            self.assertEqual(ask(self.e,q)[0],expected)
