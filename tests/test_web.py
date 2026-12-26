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
        self.e = Mock(access=Access(Path(tmp.name)))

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
                             {'pages':[dict(pageid=5,extract='Точный текст')]}]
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
