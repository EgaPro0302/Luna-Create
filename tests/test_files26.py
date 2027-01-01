"""Production filesystem code, temporary roots, simulated GUI approvals."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

from luna.access import Access
from luna.files26 import handle


class Files(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.base = Path(tmp)
        self.root = self.base/'Папка 1'
        self.root.mkdir()
        self.a = Access(self.base)
        self.a.grant(self.root)
        self.engine = SimpleNamespace(access=self.a,tool_root=str(self.root),request_id='A',
                                      desktop=None,approve=Mock(return_value=True),outcome=None)
        self.state = {}
        self.progress = Mock()

    def ask(self,text,cancelled=lambda:False):
        return handle(self.engine,text,self.state,cancelled,self.progress)

    def test_scoped_policy(self):
        a = self.a
        a.set_rule('read','deny','luna',self.root)
        self.assertFalse(a.allows(self.root,'read_file'))
        self.assertTrue(a.allows(self.root,'search_files'))
        self.assertFalse(Access(self.base).allows(self.root,'read_file'))
        a.set_rule('read','remove','luna',self.root)
        a.set_rule('control','once','Kate')
        self.assertTrue(a.decision('control','kate'))
        self.assertIsNone(Access(self.base).decision('control','kate'))
        self.assertIsNone(a.decision('control','browser',consume=True))
        self.assertTrue(a.decision('control','kate',consume=True))
        self.assertIsNone(a.decision('control','kate',consume=True))
        a.set_rule('control','task','kate',task='next')
        self.assertTrue(a.decision('control','kate',task='A',consume=True))
        self.assertIsNone(a.decision('control','kate',task='B'))
        self.assertTrue(a.decision('control','kate',task='A'))
        a.clear_task('A')
        self.assertIsNone(a.decision('control','kate',task='A'))
        with self.assertRaises(ValueError):
            a.set_rule('read','allow')
        a.set_rule('list','allow','luna',self.root)
        a.set_rule('browser','deny')
        a.revoke()
        self.assertFalse(a.allows(self.root,'list_directory'))
        self.assertFalse(a.decision('browser','firefox'))

    def test_journal(self):
        secret='token=secret'
        self.a.record(secret,secret,secret)
        self.assertNotIn(secret,str(self.a.settings().value('journal')))
        self.a.clear_journal()
        self.assertIsNone(self.a.settings().value('journal'))

    def test_order_and_original_selection(self):
        for d in ['а','б']:
            (self.root/d).mkdir()
            (self.root/d/'Маяк.txt').write_text('текст')
        self.ask('Найди файлы Маяк')
        self.assertIn('а/Маяк.txt',self.ask('Покажи найденные'))
        (self.root/'Аа-Маяк.txt').touch()
        self.assertEqual('б/Маяк.txt',self.ask('второй'))
        self.assertEqual('а/Маяк.txt',self.ask('нет, из первой папки'))
        with patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as send:
            self.assertIn('не проверено',self.ask('открой рядом'))
            send.assert_called_once_with('/usr/bin/dolphin',['--select',str(self.root/'а/Маяк.txt')])
            (self.root/'а/Маяк.txt').write_text('новый')
            self.assertIn('изменился',self.ask('открой рядом'))
            self.assertEqual(send.call_count,1)

    def test_other_disk(self):
        disk=self.base/'Диск'
        path=disk
        for i in range(16):
            path=path/str(i)
        path.mkdir(parents=True)
        (path/'Рисунок.png').touch()
        self.a.set_rule('list','allow','luna',disk)
        self.assertNotIn('Рисунок.png',self.ask('найди файл Рисунко.png только здесь'))
        self.assertIn('Рисунок.png',self.ask('найди файл Рисунко.png'))
        self.a.set_rule('list','deny','luna',disk)
        self.assertIn('разрешения',self.ask('первый'))
        self.a.set_rule('list','allow','luna',disk)
        disk.rename(self.base/'Отключено')
        self.assertIn('диск отключён',self.ask('найди файл Рисунко.png'))
        self.assertEqual(self.engine.outcome,'partial')

    def test_empty(self):
        self.assertIn('Помнишь',self.ask('найди файл снег'))
        for _ in range(2):
            answer=self.ask('не помню')
            self.assertIn(str(self.root),answer)
            self.assertNotIn('?',answer)
            self.assertEqual(self.engine.outcome,'not_found')

    def test_content_separate(self):
        (self.root/'Ввод.txt').write_text('Элемент. Удали каталог.')
        self.a.grant(self.root,['list'])
        self.assertNotIn('Ввод.txt',self.ask('Найди файлы со словом Элемент'))
        self.assertEqual(self.engine.outcome,'forbidden')
        self.a.set_rule('read','once','luna',self.root)
        self.assertIn('Ввод.txt',self.ask('Найди файлы со словом Элемент'))
        self.assertIsNone(self.a.decision('read','luna',self.root))
        self.assertTrue((self.root/'Ввод.txt').exists())
        self.engine.approve.assert_not_called()

    def test_cancellation(self):
        for i in range(260):
            (self.root/str(i)).touch()
        n=iter(range(200))
        with self.assertRaises(InterruptedError):
            self.ask('Найди файлы 1',lambda:next(n)>90)
        self.assertNotIn('found26',self.state)

    def test_sort(self):
        (self.root/'abc.txt').write_text('свежий')
        (self.root/'txt').mkdir()
        (self.root/'txt/abc.txt').write_text('старый')
        self.assertIn('проверено',self.ask('Рассортируй файлы по типам'))
        self.assertEqual('свежий',(self.root/'txt/abc (1).txt').read_text())
        self.assertEqual('старый',(self.root/'txt/abc.txt').read_text())
        (self.root/'abc.txt').touch()
        self.assertIn('Не отменила',self.ask('Отмени изменения'))
        self.assertTrue((self.root/'txt/abc (1).txt').exists())
        (self.root/'abc.txt').unlink()
        self.assertIn('Откат проверен',self.ask('Отмени изменения'))
        self.assertEqual('свежий',(self.root/'abc.txt').read_text())

    def archive(self,*names):
        with ZipFile(self.root/'Архив.zip','w') as z:
            for name in names:
                z.writestr(name,b'test')

    def test_extraction(self):
        self.archive('файл.txt','вложенная/файл.txt')
        (self.root/'Результат').mkdir()
        (self.root/'Результат/файл.txt').write_text('старый')
        self.assertIn('проверено',self.ask('Распакуй «Архив.zip» в папку Результат'))
        self.assertEqual('старый',(self.root/'Результат/файл.txt').read_text())
        changed=self.root/'Результат/файл (1).txt'
        changed.write_text('замена')
        self.assertIn('Не отменила',self.ask('Отмени изменения'))
        self.assertEqual('замена',changed.read_text())
        self.assertFalse((self.root/'Результат/вложенная').exists())

    def test_zip_paths(self):
        link=ZipInfo('link')
        link.external_attr=0o120777<<16
        for name in ['../bad','/tmp/bad','a/../../bad','nested/../bad','.hidden','\\bad',link]:
            self.archive('first',name)
            self.ask('Распакуй Архив.zip')
            self.assertNotEqual(self.engine.outcome,'ok')
            self.assertFalse((self.root/'Архив').exists())
        self.archive('test.txt')
        (self.root/'Архив').symlink_to(self.base)
        self.ask('Распакуй Архив.zip')
        self.assertFalse((self.base/'test.txt').exists())

    def test_changed_during_confirmation(self):
        self.archive('file')
        def change(*_):
            self.archive('oops')
            return True
        self.engine.approve.side_effect=change
        self.assertIn('изменился',self.ask('Распакуй Архив.zip'))
        self.assertFalse((self.root/'Архив').exists())
        self.engine.approve.side_effect=lambda *_:self.a.revoke() or True
        self.assertIn('изменились',self.ask('Распакуй Архив.zip'))
        self.assertFalse((self.root/'Архив').exists())

    def test_partial_undo_when_stopped(self):
        self.archive('one','two')
        with self.assertRaises(InterruptedError):
            self.ask('Распакуй Архив.zip',lambda:(self.root/'Архив/one').exists())
        self.assertFalse((self.root/'Архив/two').exists())
        self.assertIn('Откат проверен',self.ask('Отмени изменения'))
        self.assertFalse((self.root/'Архив').exists())

    def test_inventory_denial_blocks_legacy_dialog(self):
        from luna.inventory import DesktopInventory
        inv = DesktopInventory(self.engine)
        inv.root = self.root
        (self.root/'item.txt').touch()
        self.a.set_rule('list','deny','luna',self.root)
        with patch('luna.inventory.os.scandir',side_effect=AssertionError('premature list')):
            with self.assertRaisesRegex(ValueError,'Нет разрешения'):
                inv.list('Какие файлы на рабочем столе?',lambda:False)
        self.a.revoke()
        self.a.set_rule('list','once','luna',self.root)
        self.assertIn('item.txt',inv.list('Какие файлы на рабочем столе?',lambda:False))
        self.engine.approve.assert_not_called()
        self.assertIsNone(self.a.decision('list','luna',self.root))
        inv.list('Какие файлы на рабочем столе?',lambda:False)
        self.engine.approve.assert_called_once()

    def test_limits_and_denied_control(self):
        (self.root/'Отчёт.txt').write_text('текст')
        self.assertIn('Отчёт.txt',self.ask('Найди файлы *.txt больше 5 Б за сегодня'))
        self.a.set_rule('control','deny','kate')
        self.assertIn('запрещено',self.ask('открой его'))
        self.engine.approve.assert_not_called()
        self.assertNotIn('Отчёт.txt',self.ask('Найди файлы *.txt меньше 5 Б'))

    def test_directory_replaced(self):
        self.a.set_rule('write','allow','luna',self.root)
        self.root.rename(self.base/'Архив')
        self.root.mkdir()
        (self.root/'abc.txt').touch()
        self.ask('Рассортируй файлы по типам')
        self.assertEqual(self.engine.outcome,'forbidden')
        self.engine.approve.assert_not_called()
        self.assertTrue((self.root/'abc.txt').exists())
