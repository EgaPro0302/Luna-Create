from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from benchmarks.desktop_p0 import Engine,setup
from luna import navigator26 as nav,web


class Navigator(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,root)
        self.c=self.e.desktop.controller
        self.c.stop.wait=Mock()
        self.c.launch=Mock(return_value='Окно подтверждено')
        self.e.access.settings().setValue('control',True)
        self.e.access.settings().setValue('internet','auto')
        self.state=dict(chat_id=1)
        self.default=self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))
        self.enterContext(patch('luna.web.public_ip'))
        self.exchange=self.enterContext(patch('luna.browser.exchange'))
        self.send=self.enterContext(patch('luna.web.open_url',return_value=web.Delivered('sent')))
        self.first={'session':'p','window':4,'tab':1}
        self.second=dict(self.first,tab=7)
        self.observed=dict(state='ready',ref=self.first)
        self.created=dict(state='created',ref=self.second,before=self.first)
        self.stopped=False

    def ask(self,text):
        return nav.handle(self.e,text,self.state,lambda:self.stopped,Mock())

    def music(self):
        return nav.music(self.e,'soundcloud','likes','browser',self.state,lambda:self.stopped,Mock())

    def test_handler_refresh_override(self):
        self.ask('Открой браузер')
        self.default.return_value='chromium'
        self.ask('Запусти браузер')
        self.ask('Открой через фаер фокс')
        self.assertEqual([x.args[0] for x in self.c.launch.call_args_list],['firefox','chromium','firefox'])
        self.e.access.settings().setValue('prefs/browser','firefox')
        self.ask('Запусти браузер')
        self.assertEqual(self.c.launch.call_args.args[0],'firefox')

    @patch('luna.web.public_results')
    def test_search_and_switch(self,results):
        results.return_value=[dict(ad=True,url='https://advert.org/'),
            dict(url='https://nova.com.example.org/'),dict(url='https://nova.org/')]
        self.exchange.side_effect=[self.observed,self.created,dict(state='verified'),
                                   dict(state='switched'),dict(state='switched')]
        self.assertIn('Первый результат',self.ask('найди Nova и зайди по первой ссылке'))
        self.assertEqual(self.e.outcome,'ok')
        self.ask('теперь сделай вкладку активной')
        self.ask('вернись на предыдущую')
        calls=[c.args[0] for c in self.exchange.call_args_list]
        self.assertEqual(calls[1]['url'],'https://nova.org/')
        self.assertEqual([c['ref'] for c in calls[-2:]],[self.second,self.first])

    def test_reject_lookalikes_download_and_ad(self):
        self.assertEqual(nav.first_result('ВК',[dict(url='https://vk.com/evil.exe'),
            dict(url='https://vk.biz/'),dict(url='https://vk.ru.evil.org/'),
            dict(url='https://v-k.org/')]),(None,True))
        self.assertEqual(nav.first_result('ВК',[dict(url='https://vk.com/')]),('https://vk.com/',False))
        self.assertIsNone(nav.first_result('Nova',[dict(url='https://nova.com/'),
                                                     dict(url='https://nova.org/')])[0])
        fixture=b'<tr class="ad"><a class="result-link" href="https://ad.org/">A</a></tr><tr><a class="result-link" href="https://ok.org/">B</a></tr>'
        with patch('luna.web.download',return_value=fixture):
            self.assertEqual(web.public_results('test',Mock()),[dict(url='https://ok.org/',title='B')])

    def test_login_then_verify_no_duplicate(self):
        self.exchange.side_effect=[self.observed,self.created,dict(state='login'),
            dict(state='known',ref=self.second,active=True),dict(state='playing')]
        self.assertIn('вход',self.music())
        self.assertEqual(self.e.outcome,'waiting')
        self.state.clear()
        self.music()
        self.assertEqual(self.e.outcome,'ok')
        calls=[c.args[0] for c in self.exchange.call_args_list]
        self.assertEqual(sum(m['op']=='visit' for m in calls),1)
        self.assertEqual(calls[1]['url'],'https://soundcloud.com/you/likes')
        self.assertEqual(calls[-1]['ref'],self.second)

    def test_empty_changed_unknown(self):
        for state in ('empty','changed','unverified','mismatch','permission'):
            self.exchange.side_effect=[dict(state='known',ref=self.second,active=True),dict(state=state)]
            self.music()
            self.assertNotEqual(self.e.outcome,'ok')

    def test_offline_handoff(self):
        self.exchange.side_effect=FileNotFoundError
        self.music()
        self.music()
        self.send.assert_called_once()
        self.assertEqual(self.e.outcome,'waiting')

    def test_denial_and_cancellation(self):
        self.e.access.set_rule('media','deny','firefox')
        with self.assertRaises(ValueError):
            self.music()
        self.e.access.set_rule('media','remove','firefox')
        def stop(*args):
            self.stopped=True
            return self.observed
        self.exchange.side_effect=stop
        with self.assertRaises(InterruptedError):
            self.music()
        self.send.assert_not_called()
        self.exchange.assert_called_once()

    @patch('luna.audio.players')
    def test_video_bound_to_tab(self,players):
        self.exchange.side_effect=[self.observed,self.created,dict(state='verified'),
            dict(state='video',id='abcdefghij0'),self.observed,self.created,dict(state='permission'),
            dict(state='verified'),dict(state='playing'),dict(state='volume'),dict(state='paused')]
        self.ask('открой ютуб')
        self.ask('включи первое видео')
        self.assertEqual(self.e.outcome,'waiting')
        for q in ['продолжи','потише','поставь на паузу']:
            self.ask(q)
            self.assertEqual(self.e.outcome,'ok')
            self.assertEqual(self.exchange.call_args.args[0]['ref'],self.second)
        self.assertIn('весь браузер',self.ask('закрой его'))
        players.assert_not_called()

    @patch('luna.audio._bus')
    @patch('luna.audio.players')
    def test_session_owner_pinned(self,players,bus):
        key='org.mpris.MediaPlayer2.Test'
        players.return_value={key:':1.32'}
        bus.side_effect=[.5,None,.4]
        self.ask('потише')
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(bus.call_args_list[1].args[:2],('set-property',':1.32'))
        players.return_value={key:':1.33'}
        self.assertIn('отключён',self.ask('поставь на паузу'))
        self.assertEqual(bus.call_count,3)

    def test_chat_scoped_search_through_engine(self):
        from benchmarks.desktop_p0 import ask
        self.exchange.side_effect=[self.observed,self.created,dict(state='verified'),
                                   dict(state='switched'),dict(state='switched')]
        with patch('luna.web.public_results',return_value=[dict(url='https://example.org/')]):
            for q in ['открой браузер','найди Example и зайди по первой ссылке',
                      'теперь сделай вкладку активной','вернись на предыдущую']:
                response=ask(self.e,q)
                self.assertEqual(self.e.outcome,'ok',response)
            self.assertEqual(self.exchange.call_args.args[0]['ref'],self.first)
            ask(self.e,'вернись на предыдущую',chat=2)
            self.assertEqual(self.e.outcome,'waiting')
        self.assertEqual(self.exchange.call_count,5)
        self.e.start.assert_not_called()

    def test_music_wait_grant_through_engine(self):
        from benchmarks.desktop_p0 import ask
        self.exchange.side_effect=[self.observed,self.created,dict(state='permission'),
            dict(state='known',ref=self.second,active=True),dict(state='playing')]
        ask(self.e,'Включи музыку из моих лайков в Саундклауде в браузере')
        self.assertEqual(self.e.outcome,'waiting')
        ask(self.e,'Продолжи')
        self.assertEqual(self.e.outcome,'ok')
        self.assertIn('Включить лайки в SoundCloud через браузер?',ask(self.e,'Вруби музыку')[0])
        self.assertEqual(self.exchange.call_count,5)
        self.e.start.assert_not_called()
