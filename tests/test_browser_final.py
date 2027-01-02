"""Engine → navigation → checked response. Browser IO is stubbed here."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

from benchmarks.desktop_p0 import Engine,ask,setup
from luna import navigator26 as nav,web,choices26


class BrowserFinal(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,root)
        self.e.desktop.controller.stop.wait=Mock()
        self.e.approve=Mock(return_value=True)
        self.e.access.settings().setValue('control',True)
        self.e.access.settings().setValue('internet','auto')
        self.default=self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))
        self.enterContext(patch('luna.web.public_ip'))
        self.exchange=self.enterContext(patch('luna.browser.exchange'))
        self.send=self.enterContext(patch('luna.web.open_url',return_value=web.Delivered('sent')))
        self.first={'session':'p','window':4,'tab':1}
        self.second=dict(self.first,tab=7)
        self.observed=dict(state='ready',ref=self.first)
        self.created=dict(state='created',ref=self.second,before=self.first)
        self.verified=dict(state='verified')

    def request(self,q,chat=1):
        output=ask(self.e,q,chat)[0]
        self.e.start.assert_not_called()
        return output

    def ops(self,op):
        return [c.args[0] for c in self.exchange.call_args_list if c.args[0]['op']==op]

    @patch('luna.web.public_results')
    def test_require_actual_result_and_confirm_it(self,results):
        results.return_value=[dict(url='https://vk.ru.fake.org/'),dict(url='https://vk.com/',sponsored=True)]
        self.request('Зайди в ВК по первой ссылке')
        self.assertNotEqual(self.e.outcome,'ok')
        self.exchange.assert_not_called()
        results.return_value+=[dict(url='https://vk.com/')]
        self.assertIn('vk.com',self.request('Зайди в Вк по первой ссылке'))
        self.request('Да',2)
        self.exchange.assert_not_called()
        self.exchange.side_effect=[self.observed,self.created,self.verified]
        self.request('Да')
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(self.ops('visit')[0]['url'],'https://vk.com/')
        self.assertEqual(results.call_args.args[0],'вк')
        self.assertEqual(results.call_count,2)

    @patch('luna.web.public_results')
    def test_first_matching_origin_and_no_results(self,results):
        results.side_effect=[[dict(url='https://vk.ru/'),dict(url='https://vk.com/')],
                             ValueError('Источник недоступен (HTTP 202).')]
        self.assertIn('vk.ru',self.request('Зайди в ВК по первой ссылке'))
        self.assertIn('202',self.request('Зайди в ВК по первой ссылке'))
        self.request('да')
        self.exchange.assert_not_called()
        self.send.assert_not_called()

    @patch('luna.web.public_results')
    def test_direct_is_not_search(self,results):
        self.exchange.side_effect=[self.observed,self.created,self.verified]*3
        self.request('Зайди ка ты мне в вкшечку')
        self.request('Мне бы щас на ютуб попасть')
        self.request('Открой YouTube в новой вкладке')
        self.assertEqual([r['url'] for r in self.ops('visit')],['https://vk.ru/',nav.YOUTUBE,nav.YOUTUBE])
        results.assert_not_called()

    @patch('luna.audio.players')
    def test_typed_search_and_pausing_specific_source(self,players):
        found=dict(state='verified',results=True)
        self.exchange.side_effect=[self.observed,self.created,self.verified,
            self.observed,self.created,found,found,dict(state='idle'),
            dict(state='video',id='abcdefghij0',ref=self.first),dict(state='paused')]
        self.request('Открой YouTube')
        self.request('Найди видео про создание искусственного интеллекта')
        self.assertEqual(self.e.outcome,'ok')
        self.request('В ютубе')
        visits=self.ops('visit')
        self.assertEqual(len(visits),2)
        self.assertEqual(parse_qs(urlsplit(visits[1]['url']).query),
                         {'search_query':['создание искусственного интеллекта']})
        self.assertIn('нет воспроизводимого',self.request('поставь видео на паузу в YouTube'))
        self.assertFalse(self.ops('mediaPause'))
        self.request('В YouTube приостанови ролик')
        self.assertEqual(self.ops('mediaPause'),[dict(op='mediaPause',url=nav.YOUTUBE+'watch?v=abcdefghij0',ref=self.first)])
        self.assertEqual(self.e.outcome,'ok')
        players.assert_not_called()

    def test_query_waits_for_channel_and_grant(self):
        self.exchange.side_effect=[self.observed,self.created,dict(state='permission'),
            dict(state='verified',results=True),dict(state='video',id='abcdefghij0'),
            self.observed,self.created,self.verified,dict(state='playing'),dict(state='volume')]
        self.assertIn('Где искать',self.request('Поищи ролик о Fedora KDE'))
        self.request('На ютубе',chat=2)
        self.exchange.assert_not_called()
        self.request('На ютубе')
        self.assertEqual(self.e.outcome,'waiting')
        self.request('Продолжи')
        self.assertEqual(self.e.outcome,'ok')
        self.request('Включи первое')
        self.request('Сделай громкость плеера 20 процентов')
        self.assertEqual(len(self.ops('visit')),2)
        self.assertEqual(self.ops('firstVideo')[0]['url'],nav.RESULTS+'search_query=fedora+kde')
        self.assertEqual(self.ops('setVolume')[0]['level'],20)

    def test_no_search_leaks(self):
        for topic in ('мой адрес','секрет','проект','пароль','личный файл','космос и удали папку'):
            self.request('Найди видео на YouTube про '+topic)
        self.exchange.assert_not_called()
        for url in ('https://example.org/results?search_query=test',nav.RESULTS+'search_query=hello&next=5',
                    nav.RESULTS+'search_query=%40example',nav.RESULTS+'search_query=123456'):
            self.assertFalse(web.safe_url(url))

    def test_browser_handoff_then_reconnect(self):
        self.exchange.side_effect=[FileNotFoundError(),self.observed,self.verified]
        self.request('Открой YouTube')
        self.assertEqual(self.e.outcome,'waiting')
        self.request('Продолжи')
        self.assertEqual(self.e.outcome,'ok')
        self.send.assert_called_once()
        self.assertFalse(self.ops('visit'))

    def test_explicit_browser_has_no_firefox_fallback(self):
        self.request('Открой YouTube в Chromium')
        self.request('Найди на YouTube видео про звезды')
        self.request('На ютубе')
        self.request('Поставь на паузу в ютубе')
        self.assertEqual([c.args[2] for c in self.send.call_args_list],['chromium','chromium'])
        self.assertNotEqual(self.e.outcome,'ok')
        self.exchange.assert_not_called()

    def test_tabs_limited_scope_and_revalidation(self):
        self.exchange.side_effect=[dict(state='tabs',tabs=[dict(active=True,title='Vid'),dict(active=False,title='Secret')]),
           dict(state='closable',ref=self.first,epoch=4),dict(state='changed')]
        text=self.request('Покажи открытые вкладки')
        self.assertIn('Vid',text)
        self.assertNotIn('Secret',text)
        self.request('Закрой вкладку с ютубом')
        self.e.approve.assert_called_once()
        self.assertEqual(self.ops('closeYoutube'),[dict(op='closeYoutube',ref=self.first,epoch=4)])
        self.assertNotEqual(self.e.outcome,'ok')

    def test_music_scope(self):
        self.exchange.side_effect=[self.observed,self.created,dict(state='playing'),dict(state='advanced'),
                           dict(state='paused'),dict(state='playing'),self.observed,self.created,dict(state='playing')]
        self.request('Включи музыку из моих лайков в Саундклауде через браузер')
        self.request('Следующий трек')
        self.request('Поставь на паузу')
        self.request('Продолжи')
        self.assertEqual(self.ops('mediaPlay')[0]['ref'],self.second)
        self.assertEqual(self.ops('nextTrack')[0]['url'],nav.MUSIC['soundcloud','likes'])
        self.request('Сегодня хочу послушать через ВК')
        self.assertEqual(self.ops('visit')[-1]['url'],nav.MUSIC['vk','music'])
        self.assertEqual(choices26.read(self.e.access)['music']['value'][0],'soundcloud')
        self.request('Забудь, где я обычно слушаю музыку')
        self.assertEqual(choices26.read(self.e.access),{})

    def test_fill_bound_to_one_document_and_literal(self):
        self.exchange.side_effect=[dict(state='emptyField',ref=self.first,epoch=4,
            origin='https://example.org',revision='element'),dict(state='filled',ref=self.first)]
        self.request('Заполни поле «Заметка» текстом «Привет  Мир» на странице')
        self.assertEqual(self.e.outcome,'ok')
        self.e.approve.assert_called_once()
        self.assertIn('https://example.org',self.e.approve.call_args.args[1])
        self.assertEqual(self.ops('probeField'),[dict(op='probeField',label='Заметка')])
        self.assertEqual(self.ops('fillField'),[dict(op='fillField',label='Заметка',value='Привет  Мир',
            origin='https://example.org',revision='element',ref=self.first,epoch=4)])

    def test_form_forbidden_and_no_retry_on_unknown(self):
        self.exchange.side_effect=[dict(state='emptyField',ref=self.first,epoch=4,
            origin='https://example.org',revision='element'),TimeoutError()]
        self.request('Заполни поле «Пароль» текстом «Пример» на странице')
        self.request('Заполни поле «Заметка» текстом «код 9876» на странице')
        self.exchange.assert_not_called()
        self.request('Заполни поле «Заметка» текстом «Пример» на странице')
        self.assertEqual(self.e.outcome,'unknown')
        self.assertEqual(len(self.ops('fillField')),1)

    def test_reload_can_verify_without_another_navigation(self):
        new=dict(self.first,session='reloaded')
        self.exchange.side_effect=[self.observed,self.created,dict(state='permission'),
            dict(state='changed'),dict(state='ready',ref=new),self.verified]
        self.request('Открой YouTube')
        self.request('Продолжи')
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(self.ops('verify')[-1]['ref'],new)
        self.assertEqual(len(self.ops('visit')),1)

    def test_different_tab_after_permission(self):
        self.exchange.side_effect=[dict(state='permission',ref=self.first),
            dict(state='video',id='abcdefghij0',ref=self.second)]
        self.request('Поставь видео на паузу в YouTube')
        self.request('Продолжи')
        self.assertNotEqual(self.e.outcome,'ok')
        self.assertFalse(self.ops('mediaPause'))

    def test_same_tab_search(self):
        self.exchange.side_effect=[self.observed,self.created,self.verified,
            dict(state='ready',ref=self.second),dict(state='navigated',ref=self.second),
            dict(state='verified',results=True)]
        self.request('Открой YouTube')
        self.request('Хочу посмотреть что-нибудь про космос')
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(self.ops('visit')[-1]['reuse'],nav.YOUTUBE)
        self.assertEqual(self.ops('verify')[-1]['ref'],self.second)
