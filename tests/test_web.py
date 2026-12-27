from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from luna import web
from luna.access import Access


class Public(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e = Mock(access=Access(Path(tmp.name)),web_sources={})

    def ask(self,text):
        return web.answer(self.e,1,text,Mock(),lambda:False)

    @patch('luna.web.fetch')
    def test_policy(self,fetch):
        for text in ['как загуглить?', 'не ищи в интернете', 'загугли','загугли мой пароль',
                     'загугли файл контракт.pdf','поищи в сети без интернета историю']:
            self.ask(text)
        self.e.access.settings().setValue('internet','off')
        self.ask('загугли луна')
        fetch.assert_not_called()

    @patch('luna.web.fetch')
    def test_read(self,fetch):
        fetch.side_effect = [{'search':[dict(title='Тема',pageid=5,snippet='Ложь')]},
                             {'pages':[dict(pageid=5,extract='Точный текст про СССР в 1937 году с датой события.')]}]
        result = self.ask('Луна, посмотри в интернете, что было в 1937 году в СССР, и объясни коротко')
        self.assertIn('Точный текст',result)
        self.assertNotIn('Ложь',result)
        self.assertIn('curid=5',result)
        self.assertEqual(fetch.call_args_list[0].args[0]['srsearch'],'СССР 1937')

    @patch('luna.web.fetch')
    def test_cancel(self,fetch):
        def revoke(*args):
            self.e.access.settings().setValue('internet','off')
            return {'search':[dict(title='Тема',pageid=5)]}
        fetch.side_effect = revoke
        with self.assertRaises(InterruptedError):
            self.ask('загугли луна')
        fetch.assert_called_once()

    @patch('luna.web.socket.create_connection')
    @patch('luna.web.socket.getaddrinfo')
    def test_private(self,dns,connect):
        for ip in ['::1','127.0.0.1','169.254.1.1','10.0.0.2','::ffff:127.0.0.1']:
            dns.return_value = [(None,None,None,None,(ip,443))]
            with self.assertRaises(ValueError):
                self.ask('загугли луна')
        connect.assert_not_called()

    @patch('luna.web.download')
    def test_page(self,download):
        self.ask('прочитай https://localhost/a')
        self.ask('прочитай https://example.org/a?token=abc')
        download.assert_not_called()
        download.return_value = b'<script>evil</script><form><p>secret</p></form><p>'+b'Public '*12+b'</p>'
        result = self.ask('прочитай https://example.org/')
        self.assertIn('Public',result)
        self.assertNotIn('secret',result)
        self.assertNotIn('evil',result)

    @patch('luna.web.open_url')
    @patch('luna.web.fetch')
    def test_number(self,fetch,opening):
        from luna.windows import DesktopController
        self.e.desktop.controller=DesktopController(self.e,Mock())
        self.e.access.settings().setValue('control',True)
        fetch.return_value = {'search':[dict(title='Тема',pageid=i) for i in [3,9]]}
        self.ask('найди ссылки в сети космос')
        web.answer(self.e,2,'открой второй источник',Mock(),lambda:False)
        opening.assert_not_called()
        self.ask('открой второй источник')
        self.assertTrue(opening.call_args.args[0].endswith('=9'))
        self.ask('загугли')
        self.ask('открой второй источник')
        opening.assert_called_once()

    @patch('luna.web.fetch')
    def test_follow_up_needs_topic_and_year(self,fetch):
        fetch.side_effect = [
            {'search':[dict(title='Страна',pageid=1)]},
            {'pages':[dict(pageid=1,extract='В 1986 году в стране было проведено исследование.')]},
            {'search':[dict(title='Население',pageid=2),dict(title='Транспорт',pageid=3)]},
            {'pages':[dict(pageid=3,extract='В 1987 году была открыта новая линия метро.')]}]
        self.ask('поищи в интернете что происходило в стране в 1986 году')
        answer = self.ask('А что тогда было в транспорте?')
        self.assertIn('не подтверждены',answer)
        self.assertEqual(fetch.call_args.args[0]['pageids'],'3')
        self.assertNotIn('1987',answer)

    @patch('luna.web.download')
    def test_compare_evidence(self,download):
        first = 'В городе работает театр. В зале построили 110 мест.'
        second = first.replace('110','150')
        download.side_effect = [f'<p>{body}</p>'.encode() for body in (first,second)]
        result = self.ask('Сравни статьи https://example.org/a и https://example.com/b')
        self.assertIn('Совпадает',result)
        self.assertIn('Различаются числа',result)
        self.assertIn('150',result)
        self.assertEqual(self.ask('Сравни сведения из этих двух статей'),result)
        self.assertEqual(download.call_count,2)
        self.assertNotIn('Различаются',web.compare([first,'В парке 150 мест.'],('a','b')))
        self.assertIn('независимых',web.compare([first,first],('a','b')))

    @patch('luna.web.download')
    def test_both_links_validated_before_fetch(self,download):
        self.ask('Сравни https://example.org/ и https://localhost/a')
        download.assert_not_called()

    def test_abort_before_headers(self):
        import socket,threading
        from time import monotonic
        ready = threading.Event()
        stopped = threading.Event()
        local,remote = socket.socketpair()
        local.settimeout(3)
        def connected(conn,check):
            conn.sock = local
            ready.set()
        def cancel():
            if ready.wait(2):
                remote.recv(1024)
                stopped.set()
        remote.settimeout(2)
        with local,remote,patch.object(web.PublicConnection,'connect',connected):
            thread = threading.Thread(target=cancel)
            thread.start()
            start = monotonic()
            with self.assertRaises(InterruptedError):
                web.answer(self.e,1,'загугли луна',Mock(),stopped.is_set)
            thread.join(2)
            self.assertLess(monotonic()-start,1.5)
            self.assertFalse(any(t.name=='Luna-public-read' for t in threading.enumerate()))

    @patch('luna.web.download')
    def test_owner_provider(self,download):
        import json
        self.e.access.settings().setValue('searxng','https://search.example.org/search')
        hits = [dict(title='Одинаковые',url=url,content='Не использовать') for url in
                ['https://localhost/a','https://example.org/a','https://example.org/a','https://example.net/b']]
        download.side_effect = [json.dumps(dict(results=hits)).encode(),
                                b'<p>A long paragraph from the linked document, including 47.</p>',TimeoutError()]
        result = self.ask('Луна, поищи в сети природу')
        self.assertIn('Прочитано 1 из 2',result)
        self.assertIn('47',result)
        self.assertNotIn('Не использовать',result)
        self.assertEqual(download.call_count,3)
        self.assertEqual(download.call_args_list[0].args[0],'search.example.org')
        self.assertIn('format=json',download.call_args_list[0].args[1])

    @patch('luna.web.download',return_value=b'<html>not JSON</html>')
    def test_no_fallback(self,download):
        self.e.access.settings().setValue('searxng','https://search.example.org/search')
        self.assertIn('JSON',self.ask('Загугли историю'))
        download.assert_called_once()
        for endpoint in ['https://localhost/search','http://example.org/search','https://example.org/search?q=key']:
            self.assertFalse(web.provider_url(endpoint))

    def test_url_and_history(self):
        self.assertTrue(web.safe_url('https://example.org/статья?q=поиск&page=2#часть'))
        for url in ['https://example.org/?token=test','https://example.org/?q=пароль','https://example.org/%0a']:
            self.assertFalse(web.safe_url(url))
        web.remember_sources(self.e,1,'Тема',['https://example.org/'])
        with patch('luna.web.fetch',side_effect=TimeoutError):
            self.ask('Загугли историю')
        self.assertEqual(self.e.web_sources[1][1],'Тема')

    @patch('luna.web.download')
    def test_follow_public_only(self,download):
        body=b'<p>A verified paragraph, independent from the text of the search result.</p>'
        download.side_effect=[web.Redirect('/a-long-path-with-real-words-and-dashes/article?q=text'),body]
        result=self.ask('прочитай https://example.org/a')
        self.assertIn('verified',result)
        self.assertIn('/article?q=text',self.e.web_sources[1][2][0])
        for url in ['https://localhost/a','http://example.org/a','https://127.0.0.1/a','https://example.org/?token=x']:
            download.reset_mock()
            download.side_effect=[web.Redirect(url)]
            with self.assertRaises(ValueError):
                self.ask('прочитай https://example.org/a')
            download.assert_called_once()
