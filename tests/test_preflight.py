from unittest import TestCase
from unittest.mock import patch

from luna.executive import interpret
from luna.preflight import prepare


class PreflightTests(TestCase):
    def test_conflicts(self):
        for phrase in ('Открой Firefox, не открывай Firefox',
                       'Открой, пожалуйста, Firefox, не открывай лису',
                       'Открой Fire Fox и не запускай лису',
                       'Открой Kate и Dolphin, но не открывай Dolphin',
                       'Запусти Telegram. Стоп!', 'Open Kate, do not open Kate',
                       'Луна, можешь открыть Firefox, нет, не надо?',
                       'Открой Code и не открывай VS Code',
                       'Открой браузер и не открывай Firefox',
                       'Открой Kate, ой, лучше не запускай',
                       '«Открой Firefox»', 'Как открыть Firefox?'):
            with self.subTest(phrase=phrase):
                self.assertIsNone(prepare(phrase))

    @patch('luna.catalog.entries',return_value={})
    def test_selected(self,entries):
        for phrase, target in [('Открой Code и не открывай Firefox','code'),
                               ('Запусти фаре фокс','firefox'),
                               ('Открой Dolphin, ой, лучше ви эс код','code'),
                               ('Открой Kate, нет, запусти Dolphin','dolphin'),
                               ('Открой не Firefox, а VS код','code')]:
            with self.subTest(phrase=phrase):
                self.assertEqual(interpret(prepare(phrase),[]).targets,(target,))
        self.assertEqual(prepare('Открой Firefox, ой, лучше Chrome'),'Открой Chrome')
        self.assertTrue(interpret(prepare('Открой VS Code и Firefox, только если есть оба'),[]).both)

    def test_preserve(self):
        for phrase in ('Открой папку Code','Найди как открыть Firefox',
                       'Добавь строку «Нет», но пока не открывай.',
                       'Что лучше, Chrome или Firefox?', 'Открой https://example.com/Code'):
            self.assertEqual(prepare(phrase),phrase)

class LaunchGuardTests(TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from benchmarks.desktop_p0 import Engine,setup,ask
        from unittest.mock import Mock
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,root)
        self.launch=self.e.desktop.controller.launch=Mock(return_value='OK')
        self.ask=lambda text:ask(self.e,text)

    def test_veto_and_edit(self):
        for text in ['Открой Firefox, не открывай Firefox','Как открыть Firefox?', '«Открой Firefox»']:
            self.ask(text)
        self.launch.assert_not_called()
        self.ask('Открой Code и не открывай Firefox')
        self.assertEqual(self.launch.call_args.args[0],'code')
        with patch('luna.catalog.entries',return_value={'google-chrome':object()}):
            self.ask('Открой Firefox, ой, лучше Chrome')
        self.assertEqual(self.launch.call_args.args[0],'desktop:google-chrome')

    def test_crash(self):
        from luna.task_state import Checkpoint
        from luna.storage import database
        from contextlib import closing
        with closing(database(self.e.folder)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'A','')")
        with patch.object(Checkpoint,'finish',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.ask('Открой Firefox')
        self.e.checkpoints.clear()
        self.ask('Запусти фаер фокс')
        self.launch.assert_called_once()
        self.assertEqual(self.e.outcome,'unknown')

    def test_revoke(self):
        def revoke(*args):
            self.e.access.settings().setValue('preset','deny')
            return 'OK'
        self.launch.side_effect=revoke
        self.ask('Открой Firefox и VS Code')
        self.launch.assert_called_once()
        self.assertEqual(self.e.outcome,'partial')

    def test_composition(self):
        for clause,index in [('затем найди источники и открой третий',3),
                             ('потом в браузере поищи пять сайтов по теме и открой 4-й результат',4),
                             ('далее найди пять источников по теме и открой первый источник',1)]:
            plan=interpret('Запусти Firefox и Kate, '+clause,[])
            self.assertEqual(plan.targets,('firefox','kate'))
            self.assertEqual(plan.research,index)
        self.assertEqual(interpret('Открой Kate и Firefox, если оба установлены',[]).both,True)
        self.assertNotEqual(interpret('Запусти Firefox, затем найди сайты и открой 99-й',[]).kind,'launch')

    def test_desktop_alias(self):
        for q in ['Пожалуйста, открой VS Code','Луна, можешь мне запустить VS Code?']:
            self.assertEqual(interpret(q,[]).targets,('code',))
        self.assertEqual(interpret('Мне нужен браузер, открой Firefox',[]).targets,('firefox',))
