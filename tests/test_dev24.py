from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from benchmarks.desktop_p0 import Engine, setup, ask
from benchmarks.tasks24 import OWNER
from luna import writing


class Daily(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.d=root/'Desktop'
        self.d.mkdir()
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,self.d)
        self.e.access.grant(self.d)
        self.e.desktop.controller.launch=Mock(return_value='adapter')

    def test_free(self):
        ask(self.e,OWNER[2])
        self.assertEqual(self.e.desktop.controller.launch.call_args.args[0],'code')
        ask(self.e,'Запусти Firefox, ой, лучше Kate, Firefox не открывай')
        self.assertEqual(self.e.desktop.controller.launch.call_args.args[0],'kate')
        ask(self.e,'Запусти Kate, ой, лучше Firefox, Firefox не открывай')
        ask(self.e,'Мне бы открыть Kate, но не открывай')
        self.assertEqual(self.e.desktop.controller.launch.call_count,2)

    def test_catalogue(self):
        self.assertIn('Файлы (0)',ask(self.e,OWNER[5])[0])
        (self.d/'folder.rar').mkdir()
        (self.d/'link.desktop').touch()
        for i in range(11):
            (self.d/f'a{i}.TAR.GZ').touch()
        text=ask(self.e,OWNER[5])[0]
        self.assertIn('Папки (1)',text)
        self.assertIn('Файлы (11)',text)
        self.assertNotIn('a7.',text)
        self.assertIn('Архивы (11)',ask(self.e,OWNER[6])[0])
        self.assertIn('a10.',ask(self.e,'Покажи ещё')[0])
        (self.d/'a1.TAR.GZ').unlink()
        ask(self.e,OWNER[6])
        self.assertEqual(self.e.outcome,'waiting')
        ask(self.e,OWNER[5])
        self.e.access.revoke()
        ask(self.e,OWNER[6])
        self.assertEqual(self.e.outcome,'waiting')

    def test_facts(self):
        tool,name,operand=writing.explicit(OWNER[9],'')
        self.assertEqual((tool,name),('create_file','Проверка Луны 23.txt'))
        with patch('luna.structure.generate',return_value='\n'.join(f'{i}. Одно и то же утверждение.' for i in range(5))):
            with self.assertRaises(ValueError):
                writing.prepare(None,None,operand,lambda:False)

    def test_sites(self):
        from luna.web import Delivered
        self.e.access.settings().setValue('control',True)
        self.e.access.settings().setValue('internet','auto')
        with patch('luna.web.open_url',return_value=Delivered('sent')) as deliver,patch('luna.releases.discover') as search:
            search.return_value='https://example.org/'
            ask(self.e,'Запусти Chromium и зайди там на Example')
            self.assertEqual(deliver.call_args.args[2],'chromium')
            search.return_value=('https://example.org/','https://example.org/news','release')
            ask(self.e,'Узнай последнюю стабильную версию Example')
            ask(self.e,OWNER[8])
            self.assertEqual(deliver.call_args.args[0],'https://example.org/')
            search.return_value=None
            ask(self.e,'Узнай последнюю стабильную версию Another')
            ask(self.e,OWNER[8])
            self.assertEqual(deliver.call_count,2)

    def test_offline(self):
        self.e.access.settings().setValue('internet','off')
        for q in OWNER[3],OWNER[7],OWNER[8]:
            self.assertIn('сети',ask(self.e,q)[0])
            self.assertEqual(self.e.outcome,'unavailable')

    def test_focus_intervention(self):
        import os
        self.e.access.settings().setValue('control',True)
        w=self.e.desktop.windows
        w.transition=(('window',42),('own',os.getpid()))
        w.list=Mock(return_value=[dict(id='other',pid=55,active=True),
                                  dict(id='window',pid=42,active=False,eligible=True)])
        w._query=Mock()
        ask(self.e,OWNER[4])
        w._query.assert_not_called()
        w.list.return_value=[dict(id='own',pid=os.getpid(),active=True)]
        ask(self.e,OWNER[4])
        w._query.assert_not_called()
