"""Additional fixed scenarios. Fake product index and delivery, real engine and profile."""
from unittest import TestCase
from unittest.mock import patch, Mock
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.desktop_p0 import Engine, setup, ask
from luna.web import Delivered


class Continuations(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.e = Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e, root)
        prefs = self.e.access.settings()
        prefs.setValue('control', True)
        prefs.setValue('internet', 'auto')
        self.e.desktop.controller.launch = Mock(side_effect=AssertionError('unexpected app'))
        self.send = self.enterContext(patch('luna.web.open_url', return_value=Delivered('sent')))
        self.search = self.enterContext(patch('luna.releases.discover'))
        self.search.return_value = ('https://nova.org/', 'https://nova.org/notes', 'Nova')

    def test_change(self):
        ask(self.e, 'Узнай последнюю стабильную версию Nova')
        try:
            ask(self.e, 'Луна, расскажи про Orion')
        except AssertionError as error:
            self.assertEqual(str(error), 'model')
        ask(self.e, 'Открой официальный сайт этой программы')
        self.send.assert_not_called()

    def test_address(self):
        url = 'https://example.org/C++/Wow!'
        ask(self.e, 'Открой '+url)
        self.assertEqual(self.send.call_args.args[0], url)

    def test_question(self):
        ask(self.e, 'Какая у Nova сейчас стабильная версия?')
        self.search.assert_called_once_with('Nova', True, self.search.call_args.args[2])
        ask(self.e, 'Открой её официальный сайт')
        self.assertEqual(self.send.call_args.args[0], 'https://nova.org/')

    def test_cancel_site(self):
        ask(self.e, 'Запусти Chromium и там открой сайт')
        ask(self.e, 'Cancel')
        self.search.assert_not_called()
        self.send.assert_not_called()

    def test_browser(self):
        self.search.return_value = 'https://nova.org/'
        ask(self.e, 'Зайди на сайт Nova в Chromium')
        self.assertEqual(self.send.call_args.args[::2], ('https://nova.org/', 'chromium'))

    def test_literal(self):
        ask(self.e, 'Как открыть сайт Nova в Chromium?')
        self.search.assert_not_called()
        self.send.assert_not_called()
