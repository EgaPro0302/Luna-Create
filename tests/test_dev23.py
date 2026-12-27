from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from benchmarks.desktop_p0 import Engine,setup,ask


class Actions(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.e=Engine(self.root)
        self.addCleanup(self.e.close)
        setup(self.e,self.root)
        self.launch=self.e.desktop.controller.launch=Mock(return_value='OK')

    @patch('luna.catalog.entries',return_value={})
    def test_guard(self,_):
        for text in ('Луна, как открыть Firefox?', '«Запусти Chrome»',
                     'Не открывай Firefox, а запусти лису','Запусти Chrome если удобно'):
            ask(self.e,text)
        self.launch.assert_not_called()
        ask(self.e,'Не открывай Firefox, а запусти Chrome')
        self.assertEqual(self.launch.call_count,1)
        self.assertEqual(self.launch.call_args.args[0],'google-chrome')

    def test_browser(self):
        from luna.web import navigation
        from luna.executive import resolve
        self.assertIn(resolve('хром'),('google-chrome','desktop:google-chrome'))
        self.assertEqual(navigation('Открой фаре фокс и там открой https://example.org/C++'),
                         ('https://example.org/C++','firefox'))
        self.e.access.settings().setValue('control',True)
        with patch('luna.web.public_ip'),patch('os.access',return_value=True),patch(
                'PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as run:
            ask(self.e,'Открой фаре фокс и там открой сайт')
            self.launch.assert_not_called()
            ask(self.e,'Википедию')
            run.assert_called_once_with('/usr/bin/firefox',['https://ru.wikipedia.org/'])

    def test_planner(self):
        from luna.tools import needs_planner
        from luna.context import relevant_pairs
        for q in ('Что такое файл?', 'Откуда берётся роса?', 'Какой газ растения поглощают при фотосинтезе?'):
            self.assertFalse(needs_planner(q))
        self.assertTrue(needs_planner('Что такое файл и создай файл a.txt'))
        rows=[row for i in range(25) for row in [('user',f'Назови число {i}',''),('assistant',str(i),'')]]
        self.assertEqual(relevant_pairs(rows,'Почему лёд плавает?'),[])
        self.assertEqual(relevant_pairs(rows,'Поясни последнее'),rows[-2:])

    @patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1))
    def test_grid(self,run):
        d=self.root/'Desktop'
        d.mkdir()
        setup(self.e,d)
        self.e.access.grant(d)
        (d/'aaa.desktop').touch()
        (d/'bbb').mkdir()
        for i in range(1,41):
            (d/f'item{i}.txt').touch()
        ask(self.e,'Назови файлы на рабочем столе')
        self.assertIn('40. item40.txt',ask(self.e,'Покажи ещё')[0])
        for q in ('Открой седьмой видимый значок на рабочем столе',
                  'Открой седьмой файл по расположению значков на рабочем столе'):
            ask(self.e,q)
            self.assertEqual(self.e.outcome,'no_coordinates')
            run.assert_not_called()
        ask(self.e,'Открой седьмой файл по имени на рабочем столе')
        run.assert_called_once_with('/usr/bin/xdg-open',[str(d/'item7.txt')])

    def test_public(self):
        from luna import web
        self.assertEqual(web.navigation('Открой SoundCloud')[0],'https://soundcloud.com/')
        key=(self.e.folder,1,self.e.tool_root)
        web.remember_sources(self.e,key,'раньше',['https://example.org/']*3)
        web.answer(self.e,key,'Новая тема',Mock(),lambda:False)
        with patch('luna.web.open_url') as tool:
            ask(self.e,'Открой третий')
            tool.assert_not_called()
        with patch('luna.web.read_article',return_value='Текст о погоде'):
            web.read_results(self.e,key,'извержения вулканов',False,Mock(),lambda:None,
                             [f'https://site{i}.org/' for i in range(6)],['A']*6,'Test')
            self.assertNotEqual(self.e.outcome,'ok')

    @patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1))
    def test_example(self,run):
        from luna.example import GO
        self.e.access.grant(self.root)
        one=self.root/'1.txt'
        one.write_text('other')
        book=self.root/'Книга 1.txt'
        book.touch()
        q='Открой файл Книга 1.txt и напиши туда самую простую программу на Go'
        ask(self.e,q)
        run.assert_called_once_with('/usr/bin/xdg-open',[str(book)])
        self.assertEqual(book.read_text(),GO)
        self.assertEqual(ask(self.e,'Прочитай, что получилось')[0],GO)
        self.assertEqual(one.read_text(),'other')
        ask(self.e,q)
        self.assertEqual(self.e.outcome,'waiting')
        book.write_text('changed')
        with self.assertRaises(ValueError):
            ask(self.e,'замени')
        self.assertEqual(book.read_text(),'changed')
        ask(self.e,q)
        ask(self.e,'добавь')
        self.assertEqual(book.read_text(),'changed\n'+GO)
        self.assertFalse((self.root/'main.go').exists())

    @patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1))
    def test_create_and_duplicates(self,run):
        self.e.access.grant(self.root)
        q='Открой файл Книга 1.txt и напиши туда простую программу на Go'
        ask(self.e,q)
        run.assert_not_called()
        ask(self.e,'да')
        self.assertTrue((self.root/'Книга 1.txt').is_file())
        other=self.root/'more'
        other.mkdir()
        (other/'Книга 1.txt').touch()
        ask(self.e,q)
        self.assertEqual(self.e.outcome,'waiting')
        ask(self.e,'more/Книга 1.txt')
        self.assertEqual(run.call_args.args[1],[str(other/'Книга 1.txt')])

    def test_prefs(self):
        a=ask(self.e,'Что ты умеешь, Луна?')[0]
        self.assertEqual(a,ask(self.e,'Луна, что ты умеешь?')[0])
        self.assertIn('Запланировано',a)
        ask(self.e,'Всегда открывай сайты в Brave')
        ask(self.e,'Запомни порядок файлов по имени')
        self.assertIn('brave-browser',ask(self.e,'Покажи предпочтения')[0])
        ask(self.e,'Удали предпочтения')
        self.assertNotIn('brave-browser',ask(self.e,'Покажи предпочтения')[0])

    @patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1))
    def test_fill(self,run):
        desk=self.root/'Desktop'
        desk.mkdir()
        setup(self.e,desk)
        self.e.access.grant(desk)
        for i in range(3):
            (desk/f'{i}.txt').touch()
        ask(self.e,'Открой файл на рабочем столе по имени')
        run.assert_not_called()
        ask(self.e,'второй')
        run.assert_called_once_with('/usr/bin/xdg-open',[str(desk/'1.txt')])
        self.e.desktop.controller.launch=self.launch
        ask(self.e,'Запусти Kate и Firefox, если можно')
        self.launch.assert_not_called()
        with patch('luna.applications.installed',return_value=True):
            ask(self.e,'только если есть обе')
        self.assertEqual([c.args[0] for c in self.launch.call_args_list],['kate','firefox'])

    def test_exact_name(self):
        item=Mock()
        item.names=('Луна',)
        with patch('luna.catalog.entries',return_value={'local':item}),patch('luna.catalog.verified',return_value=True):
            ask(self.e,'Открой «Луна»')
            self.assertEqual(self.launch.call_args.args[0],'desktop:local')

    def test_browser_sets(self):
        from luna.applications import default_browser
        for app in ('firefox','google-chrome','chromium','brave-browser'):
            with patch('luna.applications.installed',side_effect=lambda name:name==app):
                self.assertEqual(default_browser(''),app)
        for available in (set(),{'firefox','chromium'}):
            with patch('luna.applications.installed',side_effect=available.__contains__):
                self.assertIsNone(default_browser(''))
