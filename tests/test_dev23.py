from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from benchmarks.desktop_p0 import Engine,setup,ask


class Actions(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.e=Engine(self.root)
        self.addCleanup(self.e.close)
        setup(self.e,self.root)
        self.launch=self.e.desktop.controller.launch=Mock(return_value='OK')

    @patch('luna.catalog.entries',return_value={})
    def test_guard(self,_):
        for text in ('Луна, как открыть Firefox?', '«Запусти Chrome»',
                     'Не открывай Firefox, а запусти лису','Запусти Chrome если удобно'):
            ask(self.e,text)
        self.launch.assert_not_called()
        ask(self.e,'Не открывай Firefox, а запусти Chrome')
        self.assertEqual(self.launch.call_count,1)
        self.assertEqual(self.launch.call_args.args[0],'google-chrome')

    def test_browser(self):
        from luna.web import navigation
        from luna.executive import resolve
        self.assertIn(resolve('хром'),('google-chrome','desktop:google-chrome'))
        self.assertEqual(navigation('Открой фаре фокс и там открой https://example.org/C++'),
                         ('https://example.org/C++','firefox'))
        self.e.access.settings().setValue('control',True)
        with patch('luna.web.public_ip'),patch('os.access',return_value=True),patch(
                'PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as run:
            ask(self.e,'Открой фаре фокс и там открой сайт')
            self.launch.assert_not_called()
            ask(self.e,'Википедию')
            run.assert_called_once_with('/usr/bin/firefox',['https://ru.wikipedia.org/'])

    def test_planner(self):
        from luna.tools import needs_planner
        from luna.context import relevant_pairs
        for q in ('Что такое файл?', 'Откуда берётся роса?'):
            self.assertFalse(needs_planner(q))
        self.assertTrue(needs_planner('Что такое файл и создай файл a.txt'))
        rows=[row for i in range(25) for row in [('user',f'Назови число {i}',''),('assistant',str(i),'')]]
        self.assertEqual(relevant_pairs(rows,'Почему лёд плавает?'),[])
        self.assertEqual(relevant_pairs(rows,'Поясни последнее'),rows[-2:])
