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


class FactChecks(TestCase):
    def test_advice_and_reordered_duplicates(self):
        from luna.writing import prepare
        first = 'Река Амазонка переносит растворённые минеральные соли.'
        for second in ('Реку нужно всегда беречь и экономить.',
                       'Растворённые минеральные соли переносит река Амазонка.'):
            with self.subTest(second=second), patch('luna.structure.generate', return_value=first+'\n'+second):
                with self.assertRaises(ValueError):
                    prepare(None, None, 'два факта про Амазонку', lambda: False)

    def test_changed_mind(self):
        from luna.writing import prepare
        content = 'Деревья поглощают углекислый газ.\nКорни всасывают воду из почвы.'
        with patch('luna.structure.generate', return_value=content):
            with self.assertRaises(InterruptedError):
                prepare(None, None, 'два факта о деревьях', Mock(side_effect=[False, True]))


class ArchiveSelection(TestCase):
    def test_followup_with_small_subset(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            desk = root/'Desktop'
            desk.mkdir()
            for name in ('one.tar.zst', 'two.RAR', 'other.txt'):
                (desk/name).touch()
            e = Engine(root)
            try:
                setup(e, desk)
                e.access.grant(desk)
                ask(e, 'Покажи папки и файлы на рабочем столе')
                for query in ('А архивов среди них сколько?', 'Сколько из них — архивы?', 'Раскрой список'):
                    with self.subTest(query=query):
                        answer = ask(e, query)[0]
                        self.assertEqual(answer.splitlines(), ['Архивы (2)', 'one.tar.zst', 'two.RAR'])
            finally:
                e.close()
