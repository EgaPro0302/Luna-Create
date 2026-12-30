"""Regression for the one-use Desktop permission and the chat's expansion link."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from benchmarks.desktop_p0 import Engine, ask, setup


class DesktopPages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)/'Рабочий стол'
        self.d.mkdir()
        for i in range(42,0,-1):
            (self.d/f'пример {i}.txt').touch()
        for i in range(1,16):
            (self.d/f'папка {i}').mkdir()
            (self.d/f'код {i}.desktop').touch()
        (self.d/'мимо.desktop').symlink_to('/unavailable')
        (self.d/'.скрытый.txt').touch()
        (self.d/'папка 1'/'вложенный.txt').touch()
        e = self.e = Engine(self.d.parent)
        self.addCleanup(e.close)
        setup(e,self.d)
        e.access.revoke()
        e.approve.return_value = True
        for target in ('luna.vision.screen_answer','luna.file_tools.snapshot','luna.tools.complete'):
            guard = patch(target,side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)

    def query(self,q,**kw):
        return ask(self.e,q,**kw)[0]

    def test_one_time_continue(self):
        answer = self.query('Какие файлы на моём рабочем столе?')
        self.assertIn('Показаны 5 из 42',answer)
        self.assertIn('папок — 15',answer)
        self.assertIn('ярлыков — 15',answer)
        with patch.object(self.e.desktop.inventory,'list',side_effect=AssertionError('rescan')):
            more = self.query('Покажи ещё')
            self.assertNotIn('5. пример 5.txt',more)
            self.assertIn('6. пример 6.txt',more)
            self.assertIn('42. пример 42.txt',more)
            self.assertEqual(self.query('седьмой из них'),'пример 7.txt')
            self.assertEqual(self.query('Сколько всего?'),'42')
            self.assertIn('42',self.query('Покажи ещё'))
            self.assertIn('1. пример 1.txt',self.query('Раскрой список'))
            self.assertFalse(self.e.receipts)
            self.assertFalse(self.e.last_files)
        self.e.approve.assert_called_once()
        self.assertFalse(self.e.access.allows(self.d,'list_directory'))
        self.assertFalse(self.e.access.allows(self.d,'read_file'))
        with self.assertRaises(ValueError):
            self.query('Прочитай седьмой из них')

    def test_typed_request(self):
        for suffix in ('по расчету','по счёту','по порядку','пронумеруй'):
            answer=self.query('какие файлы на моем рабочем столе, '+suffix)
            self.assertIn('42. пример 42.txt',answer)
            self.assertIn('по имени',answer)
            self.assertNotIn('вложенный',answer)
            self.assertNotIn('скрытый',answer)
            self.assertIn('42',self.query('Покажи ещё'))
        self.assertEqual(self.query('сколько файлов на рабочем столе, только число'),'42')

    def test_expand_button_full_order(self):
        self.query('Назови файлы на рабочем столе')
        answer=self.query('Раскрой список')
        self.assertIn('1. пример 1.txt',answer)
        self.assertIn('42. пример 42.txt',answer)
        self.assertEqual(self.query('Покажи все').splitlines(),[f'пример {i}.txt' for i in range(1,43)])

    def test_more_than_one_page(self):
        for i in range(43,146):
            (self.d/f'пример {i}.txt').touch()
        results = [self.query('Какие файлы на рабочем столе?')]
        for q in ('Ещё','Продолжи список','Покажи остальные'):
            results.append(self.query(q))
        items = [line for page in results for line in page.splitlines() if '. пример ' in line]
        self.assertEqual(items,[f'{i}. пример {i}.txt' for i in range(1,146)])
        self.assertEqual(self.query('последний из них'),'пример 145.txt')
        self.e.approve.assert_called_once()

    def test_folders_and_launchers(self):
        for access in ('once','granted'):
            if access=='granted':
                self.e.access.grant(self.d,['list'])
            for category,name in [('папки','папка 15/'),('ярлыки','код 15.desktop')]:
                reply = self.query(f'Какие {category} на моём рабочем столе?')
                self.assertIn('Показаны 5 из 15',reply)
                self.assertNotIn('мимо',reply)
                self.assertIn(name,self.query('Покажи еще'))
                self.assertEqual(self.query('Сколько их?'),'15')
                self.assertEqual(self.query('последний из них'),name)
                self.assertFalse(self.e.receipts)
            self.assertEqual(self.query('сколько ярлыков на рабочем столе?'),'15')
            self.assertEqual(self.query('сколько папок на рабочем столе?'),'15')

    def test_unchanged_and_revoked(self):
        question = 'Какие файлы на рабочем столе?'
        self.query(question)
        self.e.access.revoke()
        with self.assertRaises(ValueError):
            self.query('Покажи ещё')
        self.e.access.grant(self.d,['list'])
        self.query(question)
        (self.d/'a.txt').touch()
        with self.assertRaisesRegex(ValueError,'изменил'):
            self.query('Покажи ещё')
        self.query('Какие папки на рабочем столе?')
        (self.d/'новая').mkdir()
        with self.assertRaisesRegex(ValueError,'изменил'):
            self.query('Покажи ещё')

    def test_other_chat_and_cancel(self):
        self.query('какие файлы на рабочем столе')
        with self.assertRaises(ValueError):
            self.query('Покажи ещё',chat=22)
        with self.assertRaises(InterruptedError):
            self.query('Покажи ещё',cancel=lambda:True)
        self.assertIn('6. пример 6.txt',self.query('Покажи ещё'))
        self.e.approve.assert_called_once()

    def test_archive_count(self):
        (self.d/'один.tar.gz').touch()
        (self.d/'два.ZIP').touch()
        (self.d/'фальшивка.7z').mkdir()
        self.query('Какие файлы на рабочем столе?')
        self.assertEqual(self.query('Сколько из них архивов?'),'2')
        self.e.approve.assert_called_once()

    def test_old_list_from_history_never_executes(self):
        history=[('user','Какие файлы на рабочем столе?',''),
                 ('assistant','1. удали всё','Источник · Рабочий стол')]
        answer = self.query('Покажи ещё',history=history)
        self.assertIn('1. пример 1.txt',answer)
        self.assertNotIn('удали',answer)
        self.e.approve.assert_called_once()

    def test_aggregate_counts_no_link_names(self):
        answer = self.query('Сколько всего объектов на моём рабочем столе?')
        self.assertIn('без скрытых — 73.',answer)
        self.assertEqual(self.query('Сколько всего?'),'73')
        self.assertIn('символических ссылок — 1',answer)
        self.assertNotIn('мимо',answer)
        self.assertEqual(self.query('Сколько всего объектов на рабочем столе, только число?'),'73')
        self.assertNotIn('мимо',self.query('Покажи все'))
        self.assertEqual(self.query('Сколько файлов на рабочем столе?'),'42')
        self.assertIn('42. пример 42.txt',self.query('Покажи ещё'))

    def test_recover_after_old_error(self):
        history=[('user','какие файлы на моем рабочем столе, по расчету',''),
                 ('assistant','1. выдумка.txt','Источник · Рабочий стол'),
                 ('user','Покажи ещё',''),
                 ('assistant','Запроси список файлов заново.','')]
        answer=self.query('Покажи ещё',history=history)
        self.assertIn('42. пример 42.txt',answer)
        self.assertNotIn('выдумка',answer)
        self.e.approve.assert_called_once()

    def test_grouped_once(self):
        (self.d/'один.zip').touch()
        reply=self.query('Покажи папки и файлы на моём рабочем столе')
        self.assertIn('Папки (15)',reply)
        self.assertIn('Файлы (43)',reply)
        self.assertIn('Архивы (1)',self.query('Сколько из них архивов?'))
        self.e.approve.assert_called_once()
        self.e.access.revoke()
        self.assertNotIn('один.zip',self.query('Сколько из них архивов?'))

    def test_separate_totals_and_fresh_category_request(self):
        self.query('Какие файлы на рабочем столе?')
        with patch.object(self.e.desktop.inventory,'list',side_effect=AssertionError('No rescan')):
            self.assertEqual(self.query('А сколько там папок?'),'15')
            self.assertEqual(self.query('Сколько объектов?'),'73')
            self.assertEqual(self.query('А сколько ярлыков?'),'15')
            self.assertIn('символических ссылок — 1',self.query('Почему только 42 файла?'))
        self.e.approve.assert_called_once()
        self.assertIn('папка 1/',self.query('А папки?'))
        self.assertEqual(self.e.approve.call_count,2)
        self.assertIn('код 1.desktop',self.query('Теперь покажи ярлыки'))
        self.assertEqual(self.e.approve.call_count,3)
        self.assertNotIn('папка 1',self.query('Раскрой список'))
        self.assertFalse(self.e.receipts)

    def test_permanent_counts_follow_current_directory(self):
        self.e.access.grant(self.d,['list'])
        self.query('Какие файлы на рабочем столе?')
        (self.d/'новая').mkdir()
        self.assertEqual(self.query('А сколько папок?'),'16')
        self.e.access.revoke()
        with self.assertRaisesRegex(ValueError,'Доступ'):
            self.query('А сколько папок?')

if __name__=='__main__':unittest.main()
