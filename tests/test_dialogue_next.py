"""Public regression examples plus variations, with no network or user windows."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from benchmarks.desktop_p0 import Engine, setup, ask
from luna.config import profiles
from luna.intent26 import normalize


class SpokenControl(TestCase):
    def setUp(self):
        self.enterContext(patch('luna.applications.default_browser', return_value='firefox'))
        self.enterContext(patch('luna.catalog.entries', return_value={}))
        self.enterContext(patch('luna.browser.exchange', side_effect=OSError))
        self.start = self.enterContext(patch('PySide6.QtCore.QProcess.startDetached',
                                             side_effect=AssertionError('real launch')))

    def engine(self, profile):
        root=Path(self.enterContext(TemporaryDirectory()))
        e=Engine(root,model=profile)
        self.addCleanup(e.close)
        setup(e,root)
        return e

    def test_phrase_family(self):
        for model in profiles():
            e=self.engine(model)
            launch=e.desktop.controller.launch=Mock(return_value='Проверено')
            for q in ('открой подалуйста браузер', 'запусти пожалуста калькулятор',
                      'Теперь открой Kate', 'а теперь, запусти Dolphin',
                      'Луна, можешь мне открыть фаер фокс?', 'сейчас запусти пж браузер',
                      'не могла бы ты запустить мне Кейт?', 'Открой, пожалуста, браузер!'):
                with self.subTest(model=model,q=q):
                    ask(e,q)
            self.assertEqual([x.args[0] for x in launch.call_args_list],
                             ['firefox','kcalc','kate','dolphin','firefox','firefox','kate','firefox'])
            e.start.assert_not_called()

    def test_single_permission(self):
        for model in profiles():
            e=self.engine(model)
            e.desktop.windows.list=Mock(return_value=[])
            with patch('luna.applications.installed',return_value=True):
                with self.assertRaisesRegex(ValueError,'не разрешено'):
                    ask(e,'Луна, открой пожалуйтса браузер')
            e.approve.assert_called_once()
            e.start.assert_not_called()
            self.start.assert_not_called()

    def test_false_commands(self):
        e=self.engine(next(iter(profiles())))
        launch=e.desktop.controller.launch=Mock(side_effect=AssertionError)
        for q in ('Пожалуста, не открывай браузер', 'А теперь подскажи, как открыть браузер',
                  'если скажу «открой подалуйста браузер»', '«запусти Dolphin»',
                  'Луна, как мне открыть Кейт?', 'запусти Firefox, нет, не надо'):
            ask(e,q)
        launch.assert_not_called()
        e.start.assert_not_called()

    def test_keep_literals(self):
        for q in ('открой папку Пожалуйста', 'открой подалуйста браузер.txt',
                  'запиши «пожалуста  Не  Меняй»','открой «браузер»',
                  'найди в интернете пожалуйста что такое браузер',
                  'открой /tmp/пожалуйста браузер', 'открой пожалуйста https://example.org/A'):
            self.assertEqual(normalize(q),q)
