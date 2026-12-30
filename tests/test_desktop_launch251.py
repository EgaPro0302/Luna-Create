"""Synthetic desktop queries. Never enumerate the user's desktop."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from benchmarks.desktop_p0 import Engine, ask, setup
from luna.desktop import route


class DesktopLaunch(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.root = Path(tmp) / 'Рабочий стол'
        self.root.mkdir()
        self.e = Engine(Path(tmp))
        self.addCleanup(self.e.close)
        setup(self.e, self.root)

    def test_permission_before_listing(self):
        self.e.access.revoke()
        with patch('luna.inventory.os.scandir',side_effect=AssertionError('premature list')), \
             patch.object(self.e.desktop, 'monitor',side_effect=AssertionError('screen')):
            for query in ('какие файлы на моем рабочем столе?',
                          'посмотри на мой рабочий стол и скажи какие там файлы'):
                self.assertEqual(route(query), ('inventory',''))
                with self.assertRaisesRegex(ValueError,'Нет разрешения на список'):
                    ask(self.e,query)
                self.assertEqual(self.e.approve.call_args.args[0],'Список рабочего стола')
        self.assertEqual(self.e.approve.call_count,2)

    def test_missing_directory(self):
        self.root.rmdir()
        with self.assertRaisesRegex(ValueError,'Папка рабочего стола не найдена'):
            ask(self.e,'Какие файлы на рабочем столе?')
        self.e.approve.assert_not_called()
