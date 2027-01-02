from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from benchmarks.desktop_p0 import Engine,ask,setup
from luna.page26 import safe_link


class Page(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,root)
        self.e.desktop.controller.stop.wait=Mock()
        self.e.access.settings().setValue('control',True)
        self.e.access.settings().setValue('internet','auto')
        self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))
        self.dns=self.enterContext(patch('luna.web.public_ip'))
        self.exchange=self.enterContext(patch('luna.browser.exchange'))
        self.source=dict(tab=2,window=3,session='origin')
        self.dest=dict(tab=9,window=3,session='origin')
        self.urls=['https://example.org/book','https://example.org/news']
        self.links=dict(state='links',ref=self.source,epoch=5,revision='first',links=self.urls)
        self.transfer=dict(state='created',ref=self.dest,before=self.source)

    def send(self,q,chat=1):
        output=ask(self.e,q,chat)[0]
        self.e.start.assert_not_called()
        return output

    def test_list_then_follow(self):
        self.exchange.side_effect=[self.links,self.transfer,dict(state='permission'),
                                   dict(state='verified'),dict(state='switched')]
        self.assertIn(self.urls[1],self.send('Покажи ссылки на странице'))
        self.assertIn('свежий список',self.send('Открой вторую ссылку',2))
        self.e.approve=Mock(return_value=True)
        self.send('Открой вторую ссылку')
        self.e.approve.assert_called_once()
        self.assertIn(self.urls[1],self.e.approve.call_args.args[1])
        self.assertEqual(self.e.outcome,'waiting')
        self.assertIn('example.org',self.send('Продолжи'))
        self.assertEqual(self.e.outcome,'ok')
        self.send('Вернись на предыдущую вкладку')
        messages=[c.args[0] for c in self.exchange.call_args_list]
        self.assertEqual([m['op'] for m in messages],['pageLinks','followLink','verify','verify','focus'])
        self.assertEqual(messages[1],dict(op='followLink',url=self.urls[1],ref=self.source,revision='first',epoch=5))
        self.assertEqual(messages[-1]['ref'],self.source)
        self.assertEqual(messages[-2]['ref'],self.dest)

    def test_revoked_after_list(self):
        self.exchange.return_value=self.links
        self.send('Перечисли ссылки в активной вкладке')
        self.e.access.set_rule('browser','deny','firefox')
        self.send('Перейди по первой ссылке')
        self.assertEqual(self.e.outcome,'waiting')
        self.exchange.assert_called_once()
        self.dns.assert_not_called()

    def test_no_consent_or_unknown_result(self):
        self.exchange.side_effect=[self.links,TimeoutError()]
        self.send('Покажи ссылки')
        with self.assertRaises(ValueError):
            self.send('Перейди по первой ссылке')
        self.exchange.assert_called_once()
        self.e.approve=Mock(return_value=True)
        self.send('Перейди по первой ссылке')
        self.assertNotEqual(self.e.outcome,'ok')
        self.assertIn('свежий список',self.send('Перейди по первой ссылке'))
        self.assertEqual(self.exchange.call_count,2)

    def test_read_only_labels(self):
        self.exchange.return_value=dict(state='fields',fields=[
            dict(label='Title',kind='text',required=True,value='HIDDEN'),
            dict(label='Secret',kind='password',value='HIDDEN'),
            dict(label='Пароль',kind='text',value='HIDDEN')])
        answer=self.send('Покажи поля формы')
        self.assertIn('Title',answer)
        self.assertNotRegex(answer,'HIDDEN|Secret|Пароль')
        self.assertEqual(self.exchange.call_args.args[0],dict(op='formLabels'))

    def test_scroll(self):
        self.exchange.side_effect=[dict(state='scrolled'),dict(state='stationary')]
        self.send('Прокрути страницу вниз')
        self.assertEqual(self.e.outcome,'ok')
        self.send('Пролистай страницу вверх')
        self.assertNotEqual(self.e.outcome,'ok')

    def test_allow_only_navigation(self):
        for url in ('http://a.org/','https://a.org/save.exe','https://a.org/confirm',
                    'https://a.org/key?token=abcd','https://a.org/account','https://a.org/data.zip'):
            self.assertFalse(safe_link(url))

    @patch('luna.audio._bus')
    @patch('luna.audio.players')
    def test_player_order_and_scope(self,players,bus):
        names={'org.mpris.MediaPlayer2.Z':':2.5','org.mpris.MediaPlayer2.B':':9.2'}
        players.return_value=names
        bus.side_effect=[.5,None,.4]
        self.assertIn('2. Z',self.send('Потише'))
        self.send('Плеер 2',2)
        bus.assert_not_called()
        players.return_value=dict(reversed(names.items()))
        self.send('Плеер 2')
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(bus.call_args_list[1].args[:2],('set-property',':2.5'))

    @patch('luna.audio._bus')
    @patch('luna.audio.players')
    def test_player_changed_before_choice(self,players,bus):
        names={'org.mpris.MediaPlayer2.A':':2.8','org.mpris.MediaPlayer2.B':':2.9'}
        players.return_value=names
        self.send('Поставь музыку на паузу')
        names['org.mpris.MediaPlayer2.A']=':2.99'
        self.assertIn('отключён',self.send('Плеер 1'))
        self.assertNotEqual(self.e.outcome,'ok')
        bus.assert_not_called()
