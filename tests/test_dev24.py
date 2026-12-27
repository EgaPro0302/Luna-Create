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

    def test_delivery_interrupted(self):
        from luna.web import Delivered
        self.e.access.settings().setValue('control',True)
        q='Запусти браузер и там открой сайт https://example.org'
        with patch('luna.web.open_url',side_effect=[RuntimeError(),Delivered('sent')]) as delivery:
            with self.assertRaises(RuntimeError):
                ask(self.e,q)
            ask(self.e,q)
            self.assertEqual(delivery.call_count,1)
            self.assertEqual(self.e.outcome,'unknown')
            ask(self.e,'Вкладки проверены')
            self.assertEqual(delivery.call_count,1)
            ask(self.e,q)
            self.assertEqual(delivery.call_count,2)

    def test_release_channel(self):
        from luna.releases import stable
        root='https://example.org/'
        rows=['<a href="https://example.org/">Home</a>',
              '<li><a href="next/">Example 9.0</a> (alpha)</li>',
              '<li><a href="older/">Example 7.0</a> (LTS)</li>']
        pages={root:''.join(rows)}
        self.assertIsNone(stable('Example','example.org',root, pages.__getitem__))
        pages[root]+='<li><a href="now/">Example 8.0</a> (current stable release)</li>'
        pages[root+'now/']='<article>Example 8.0<a href="updates/">Patch releases</a></article>'
        pages[root+'now/updates/']=('<article><h2>Example 8.0.2</h2>Released on April 20'
            '<li>Improve window focus after tab changes</li><li>Fix rendering issues when resizing</li></article>')
        result=stable('Example','example.org',root,pages.__getitem__)
        self.assertIn('8.0.2',result[2])
        self.assertNotIn('9.0',result[2])

    def test_mixed_negative(self):
        for text in ('Open Kate only if installed','Launch Dolphin unless busy','«Запусти Kate»'):
            ask(self.e,text)
        self.e.desktop.controller.launch.assert_not_called()

    def test_browser_matrix(self):
        from luna.web import open_url,Delivered
        url='https://example.org/C++'
        with patch('luna.web.public_ip'),patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as send:
            for name in ('firefox','google-chrome','chromium',None):
                with patch('os.access',return_value=True):
                    self.assertIsInstance(open_url(url,lambda:None,name),Delivered)
                send.assert_called_with('/usr/bin/'+(name or 'xdg-open'),[url])
            self.assertEqual(send.call_count,4)
            with patch('os.access',return_value=False),patch('luna.web.flatpak_browser',return_value=None):
                for name in ('firefox','google-chrome','chromium',None):
                    self.assertNotIsInstance(open_url(url,lambda:None,name),Delivered)
            self.assertEqual(send.call_count,4)
            with patch('os.access',side_effect=lambda p,_:p=='/usr/bin/flatpak'),patch(
                    'luna.web.flatpak_browser',return_value=object()),patch('luna.catalog.launch_args',
                    return_value=('/usr/bin/flatpak',['run','--user','org.chromium.Chromium'])):
                open_url(url,lambda:None,'chromium')
            send.assert_called_with('/usr/bin/flatpak',['run','--user','org.chromium.Chromium',url])

    def test_no_private_search(self):
        from luna.releases import discover,intent
        with patch('luna.web.public_results') as search:
            for word in ('secret/path','me@example.org','secret.txt','../../file','/home/test'):
                self.assertIsNone(discover(word,True,lambda:None))
                self.assertIsNone(intent('Узнай последнюю стабильную версию '+word))
            search.assert_not_called()

    def test_clarify_site(self):
        from luna.web import Delivered
        self.e.access.settings().setValue('control',True)
        self.e.access.settings().setValue('prefs/browser','chromium')
        with patch('luna.web.open_url',return_value=Delivered('sent')) as deliver:
            ask(self.e,'Запусти браузер и там открой сайт')
            deliver.assert_not_called()
            self.e.desktop.controller.launch.assert_not_called()
            ask(self.e,'https://example.org')
            self.assertEqual(deliver.call_args.args[2],'chromium')

    def test_no_duplicate_write(self):
        from luna.tools import perform
        q='Создай на рабочем столе текстовый файл «Зелёный сад» и напиши туда три факта о деревьях'
        original='1. Деревья поглощают углекислый газ.\n2. Корни всасывают воду из почвы.\n3. Листья испаряют часть поглощённой воды.'
        with patch('luna.structure.generate',return_value=original):
            perform(self.e,None,q,1,Mock(),Mock(),lambda:False)
            f=self.d/'Зелёный сад.txt'
            self.assertEqual(f.read_bytes(),original.encode())
            f.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                perform(self.e,None,q,1,Mock(),Mock(),lambda:False)
            self.assertEqual(f.read_bytes(),b'changed')

    def test_topic(self):
        from luna.tools import needs_planner
        self.assertFalse(needs_planner('Новая тема. Почему меняется цвет листьев?'))
        self.assertTrue(needs_planner('Новая тема. Создай файл a.txt'))
