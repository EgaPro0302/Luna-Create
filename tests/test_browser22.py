from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from luna import browser,web
from luna.access import Access


class Browser22(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e=Mock(access=Access(Path(tmp.name)),web_sources={})
        self.e.desktop.controller.action.side_effect=lambda *a:nullcontext(lambda:None)

    def ask(self,text):
        return web.answer(self.e,1,text,Mock(),lambda:False)

    @patch('luna.web.open_url')
    def test_expired_choice(self,opening):
        urls=['https://example.org/'+str(i) for i in range(3)]
        web.remember_sources(self.e,1,'астрономия',urls)
        with patch('luna.web.fetch',side_effect=TimeoutError):
            self.ask('Поищи в интернете Python')
        self.ask('Открой третий результат')
        opening.assert_not_called()
        self.ask('Вернись к теме астрономия')
        self.ask('Открой третий результат')
        self.assertEqual(opening.call_args.args[0],urls[2])

    def test_dom(self):
        reply=dict(state='read',tab=4,text='Heading\nFirst\nSecond\nThird',
                   paragraphs=['First','Second','Third'])
        with patch('luna.browser.exchange',return_value=reply):
            self.assertTrue(browser.answer(self.e,'Прочитай третий абзац',lambda:False).endswith('Third'))

    @patch('luna.web.public_ip')
    @patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1))
    def test_browser(self,start,dns):
        self.ask('Можешь открыть Википедию?')
        start.assert_called_once_with('/usr/bin/xdg-open',['https://ru.wikipedia.org/'])
        start.reset_mock()
        with patch('os.access',return_value=False):
            self.ask('Открой Википедию в Firefox')
        start.assert_not_called()

    def test_links(self):
        self.assertTrue(web.safe_url('https://docs.example.org/'+'section-name/'*150+'index?page=2'))
        for suffix in ('?q=%0dsecret','?q='+'a'*50,'?q=abc&token=secret','%252F%250a'):
            self.assertFalse(web.safe_url('https://example.org/'+suffix))

    @patch('luna.web.read_article')
    @patch('luna.web.download')
    def test_backup(self,download,read):
        import json
        hits=[dict(title='Python manual',url=f'https://site{i}.org/') for i in range(8)]
        download.return_value=json.dumps(dict(hits=hits))
        read.side_effect=lambda url,*args:'' if url==hits[1]['url'] else 'Python documentation'
        answer=self.ask('В браузере найди, Python, изучи пять сайтов')
        self.assertIn('Прочитано 5 из 6',answer)
        self.assertEqual(read.call_count,6)
        self.assertEqual(self.e.web_sources[1][2][2],hits[2]['url'])

    def test_explicit_browser(self):
        for name,expected in [('фаер фокс','firefox'),('Chrome','google-chrome'),
                              ('Chromium','chromium'),('Brave','brave-browser')]:
            self.assertEqual(web.navigation(f'Открой {name} и открой Википедию'),
                             ('https://ru.wikipedia.org/',expected))
        for q in ['не открывай Википедию','Открой Википедию, нет','Как открыть Википедию?']:
            self.assertIsNone(web.navigation(q))

    def test_composed_engine(self):
        from benchmarks.desktop_p0 import Engine,setup,ask
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            engine=Engine(root)
            self.addCleanup(engine.close)
            setup(engine,root)
            engine.access.settings().setValue('control',True)
            with patch('luna.web.public_ip'),patch('luna.web.os.access',return_value=True),patch(
                    'PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as run:
                ask(engine,'Открой фаер фокс и открой Википедию')
                run.assert_called_once_with('/usr/bin/firefox',['https://ru.wikipedia.org/'])
                self.assertEqual(engine.outcome,'sent')
                engine.access.settings().setValue('internet','off')
                ask(engine,'Открой Википедию')
                self.assertEqual(engine.outcome,'unavailable')
                self.assertEqual(run.call_count,1)

    def test_dom_rank_and_outcome(self):
        with patch('luna.browser.exchange',return_value=dict(state='read',tab=4,text='Header',
                 paragraphs=['One','Two','Three','Four'])) as exchange:
            self.assertTrue(browser.answer(self.e,'Прочитай 4-й абзац',lambda:False).endswith('Four'))
            self.assertEqual(self.e.outcome,'ok')
            browser.answer(self.e,'Покажи одиннадцатый абзац',lambda:False)
            self.assertEqual(self.e.outcome,'waiting')
            exchange.assert_called_once()
            exchange.return_value={'state':'offline'}
            browser.answer(self.e,'Что тут написано?',lambda:False)
            self.assertEqual(self.e.outcome,'unavailable')

    @patch('luna.web.read_article',return_value='Language reference')
    @patch('luna.web.download',return_value=b'{"hits":[]}')
    def test_primary_docs(self,download,read):
        self.ask('Найди документацию Python')
        links=self.e.web_sources[1][2]
        self.assertTrue(all(u.startswith('https://docs.python.org/3/') for u in links))
        self.assertEqual(len(set(links)),5)
        self.assertEqual(read.call_count,5)
        download.assert_not_called()

    @patch('luna.web.read_article',side_effect=AssertionError)
    @patch('luna.web.download',return_value=b'{"hits":[{"title":"Cooking","url":"https://kitchen.example.org/"}]}')
    def test_out_of_topic(self,download,read):
        self.assertIn('Нет подходящих',self.ask('В браузере найди, велоспорт, изучи пять сайтов'))
        read.assert_not_called()

    @patch('luna.web.download',return_value=b'<aside><nav><nav><p>Not public article text</p></nav></aside>'
           b'<main><p>Supported features and getting started with standard tooling.</p></main>')
    def test_unclosed_nav(self,download):
        body=web.read_article('https://example.org/doc/',lambda:None)
        self.assertIn('Supported features',body)
        self.assertNotIn('Not public',body)
