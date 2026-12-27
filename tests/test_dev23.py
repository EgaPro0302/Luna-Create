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
