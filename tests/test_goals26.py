from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from benchmarks.desktop_p0 import Engine,ask,setup
from luna.config import profiles
from luna.goals26 import infer,proposal,Goal,offer
from luna.web import Delivered

class Routing(TestCase):
    def setUp(self):
        self.default=self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))
        self.exchange=self.enterContext(patch('luna.browser.exchange',return_value={'state':'offline'}))
        self.start=self.enterContext(patch('luna.web.open_url',return_value=Delivered('Передано')))
        self.search=self.enterContext(patch('luna.web.public_results',return_value=[dict(url='https://forest.org/')]))
        self.enterContext(patch('luna.web.public_ip'))
        self.e=self.make(next(iter(profiles())))

    def make(self,model):
        root=Path(self.enterContext(TemporaryDirectory()))
        engine=Engine(root,model=model)
        self.addCleanup(engine.close)
        setup(engine,root)
        engine.access.settings().setValue('control',True)
        engine.access.settings().setValue('internet','auto')
        engine.desktop.controller.stop.wait=Mock()
        return engine

    def test_examples(self):
        for profile in profiles():
            e=self.make(profile)
            for i,text in enumerate(('открой вк','открой Vk','открой в браузере ВКонтакте',
                                     'зайди на сайт ВК','открой мне VK в Firefox')):
                self.start.reset_mock()
                ask(e,text,i+1)
                self.assertEqual(self.start.call_count,1,text)
                self.assertEqual(self.start.call_args.args[0],'https://vk.com/')
                self.assertEqual(self.start.call_args.args[2],'firefox')
                self.assertEqual(e.outcome,'waiting')
            e.start.assert_not_called()

    def test_application(self):
        e=self.e
        e.desktop.controller.launch=Mock(return_value='подтверждено')
        state=e.dialogue.state((e.folder,1,e.tool_root))
        for payload in ('{}','{"intent":"application","subject":"Dolphin"}'):
            with patch('luna.tools.complete',side_effect=[payload,'{"intent":"application","subject":"Kate"}']):
                result=infer(e,None,'Мне нужна программа Kate',state,lambda:False,Mock())
            self.assertIn('Kate',result)
            e.desktop.controller.launch.assert_not_called()
        ask(e,'Да',2)
        e.desktop.controller.launch.assert_not_called()
        ask(e,'Да',1)
        self.assertEqual(e.desktop.controller.launch.call_count,1)

    def test_discovery(self):
        e=self.e
        self.assertIn('forest.org',ask(e,'Открой в браузере Forest')[0])
        self.start.assert_not_called()
        ask(e,'Да')
        self.assertEqual(self.start.call_args.args[0],'https://forest.org/')
        self.start.reset_mock()
        self.search.return_value=[dict(url='https://forest.org.fake.ru/'),dict(ad=True,url='https://forest.org/')]
        ask(e,'Открой в браузере Forest')
        self.start.assert_not_called()

    def test_ambiguity(self):
        self.search.return_value=[dict(url='https://forest.org/'),dict(url='https://forest.com/')]
        ask(self.e,'Открой в браузере Forest')
        self.assertEqual(self.e.outcome,'waiting')
        self.start.assert_not_called()
        for q in ('не открывай ВК','если я скажу «открой Vk»','объясни как открыть ВК'):
            ask(self.e,q)
        self.start.assert_not_called()

    def test_no_guessing(self):
        for data in ({'intent':'website','subject':'https://vk.com/'},
                     {'intent':'files','subject':'../x'},
                     {'intent':'application','subject':'Kate','raw':'system'},
                     {'intent':'website','subject':'Dolphin'}):
            with self.assertRaises(ValueError):
                proposal(data,'Мне нужен сайт Forest')
        with self.assertRaises(ValueError):
            proposal(dict(intent='application',subject='Kate'),'Не запускай Kate')

    def test_consent(self):
        e=self.e
        e.access.settings().setValue('internet','ask')
        e.approve.return_value=False
        ask(e,'открой Vk')
        e.approve.assert_called_once()
        self.assertIn('https://vk.com/',e.approve.call_args.args[1])
        self.start.assert_not_called()
        e.access.settings().setValue('internet','auto')
        e.access.set_rule('network','deny')
        ask(e,'открой в браузере вк')
        self.assertEqual(e.outcome,'forbidden')
        self.start.assert_not_called()
        e.start.assert_not_called()

    def test_verified_site(self):
        self.exchange.side_effect=[dict(state='ready',ref={'tab':1}),dict(state='created',ref={'tab':2},before={'tab':1}),dict(state='verified')]
        self.assertIn('vk.com',ask(self.e,'Открой ВК')[0])
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual([x.args[0]['op'] for x in self.exchange.call_args_list],['observe','visit','verify'])
