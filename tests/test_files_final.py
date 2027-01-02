"""Integration with Engine and real temporary files. No system windows or network."""
from datetime import datetime, timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from benchmarks.desktop_p0 import ask, Engine, setup


class WorkspaceTests(TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(TemporaryDirectory()))
        self.root=self.home/'Тест'
        self.root.mkdir()
        self.engine=Engine(self.home)
        self.addCleanup(self.engine.close)
        setup(self.engine,self.root)
        self.engine.access.grant(self.root)
        self.engine.approve.return_value=True
        self.launch=self.enterContext(patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)))

    def send(self,q,chat=1,cancel=lambda:False):
        return ask(self.engine,q,chat,cancel=cancel)[0]

    def test_scoped_read_compare(self):
        here=self.root/'Nova'
        here.mkdir()
        (self.root/'secret.txt').write_text('вне области')
        (here/'01.txt').write_text('Зима\n-15')
        second=here/'02.txt'
        second.write_text('Лето\n+20')
        (here/'03.exe').touch()
        self.assertIn('Nova',self.send('Поищи папку с проектом Nova'))
        self.send('Открой её')
        self.assertEqual(self.launch.call_args.args[1],[str(here)])
        result=self.send('Найди все текстовые документы в этой папке')
        self.assertNotIn('secret',result)
        self.assertNotIn('03.exe',result)
        (here/'00.txt').touch()
        self.assertIn('Лето',self.send('Прочитай второй'))
        self.assertIn('Зима',self.send('А теперь первый'))
        changes=self.send('Сравни их содержимое')
        for s in ('Лето','Зима','-15','+20'):
            self.assertIn(s,changes)
        second.write_text('подмена')
        self.assertIn('изменился',self.send('Сравни их содержимое'))
        here.rename(self.root/'другая')
        here.mkdir()
        (here/'подмена.txt').touch()
        self.assertIn('изменилась',self.send('Найди документы в этой папке'))

    def test_search_retry_filters(self):
        deep=self.root/'1/2/3/4/5/6/7/Аэропорт'
        deep.mkdir(parents=True)
        old=self.root/'старый.txt'
        old.touch()
        t=(datetime.now()-timedelta(days=1)).timestamp()
        os.utime(old,(t,t))
        (deep/'заметка.md').write_text('звёздный дождь')
        self.assertNotIn('старый.txt',self.send('Найди файлы, которые я изменял сегодня'))
        self.assertIn('заметка.md',self.send('Найди документы с фразой «звёздный дождь» внутри'))
        self.assertNotIn('Аэропорт',self.send('Найди вложенную папку Аэропилт'))
        self.assertIn('Аэропорт',self.send('Поищи глубже'))
        self.assertIn('заметка.md',self.send('Найди самый свежий текстовый документ только здесь'))
        self.launch.assert_not_called()

    def create(self):
        self.send('Создай папку Опыты')
        self.send('Создай в ней текстовый файл «Зелёный сад»')
        path=self.root/'Опыты/Зелёный сад.txt'
        self.assertTrue(path.is_file())
        return path

    def test_generated_document_archive_undo(self):
        dest=self.root/'Отчёты'
        dest.mkdir()
        (dest/'Пусто').mkdir()
        path=self.create()
        with patch.object(self.engine,'start',return_value=None),patch(
                'luna.structure.generate',side_effect=['\n'.join(f'{i}. План {i}' for i in range(1,11)),
                                                      '\n'.join(f'{i}. Идея {i}' for i in range(1,6))]):
            self.send('Запиши десять идей для развития Nova')
            first=path.read_text()
            self.assertEqual(len(first.splitlines()),10)
            self.send('Добавь ещё пять, не удаляя предыдущие')
        all_text=path.read_text()
        self.assertTrue(all_text.startswith(first))
        self.assertEqual(len(all_text.splitlines()),15)
        self.send('Переименуй файл в Идеи')
        original=path.with_name('Идеи.txt')
        self.assertEqual(original.read_text(),all_text)
        self.assertEqual(self.send('Куда я сохранил тот документ, который только что делал?'),str(original))
        self.assertNotIn(str(original),self.send('Где я сохранил документ?',chat=2))
        self.send('Сделай копию файла')
        self.send('Перемести копию в папку Отчёты')
        copy=dest/'Идеи — копия.txt'
        self.assertEqual(copy.read_text(),original.read_text())
        self.send('Заархивируй эту папку')
        archive=self.root/'Отчёты.zip'
        with ZipFile(archive) as z:
            self.assertEqual(z.read('Отчёты/'+copy.name),original.read_bytes())
            self.assertIn('Отчёты/Пусто/',z.namelist())
        self.send('Отмени последнее действие')
        self.assertFalse(archive.exists())
        self.assertTrue(copy.exists())
        tree=self.send('Покажи итоговую структуру')
        self.assertIn('Отчёты/'+copy.name,tree)

    def test_change_during_confirmation(self):
        path=self.create()
        def tamper(*_):
            path.write_text('ручная правка')
            return True
        self.engine.approve.side_effect=tamper
        self.send('Переименуй файл в Заметки')
        self.assertNotEqual(self.engine.outcome,'ok')
        self.assertEqual(path.read_text(),'ручная правка')
        self.send('Заархивируй эту папку')
        self.assertFalse((self.root/'Опыты.zip').exists())

    def test_undo_keeps_modified_archive_and_collision(self):
        path=self.create()
        target=self.root/'Опыты.zip'
        target.write_bytes(b'old')
        self.send('Заархивируй эту папку')
        self.assertEqual(target.read_bytes(),b'old')
        target.unlink()
        self.send('Упакуй эту папку в ZIP')
        self.assertTrue(target.is_file())
        target.write_bytes(b'new')
        self.send('Отмени последнее действие')
        self.assertEqual(target.read_bytes(),b'new')
        self.assertTrue(path.is_file())
        self.assertEqual(self.engine.outcome,'partial')

    def test_archive_cannot_follow_or_read_without_access(self):
        path=self.create()
        unsafe=path.parent/'external'
        unsafe.symlink_to(self.home)
        self.send('Заархивируй эту папку')
        self.assertFalse((self.root/'Опыты.zip').exists())
        unsafe.unlink()
        self.engine.access.set_rule('read','deny','luna',self.root)
        self.send('Заархивируй эту папку')
        self.assertEqual(self.engine.outcome,'forbidden')
        self.assertFalse((self.root/'Опыты.zip').exists())

    def test_directory_set_and_stop(self):
        self.send('Создай на тестовом рабочем столе папку Сборка, внутри Архив, Документы и «Фото и видео»')
        path=self.root/'Сборка'
        self.assertEqual(sorted(p.name for p in path.iterdir()),['Архив','Документы','Фото и видео'])
        with self.assertRaises(InterruptedError):
            self.send('Создай папку Макет, внутри Один и Два',cancel=lambda:(self.root/'Макет/Один').exists())
        self.assertFalse((self.root/'Макет/Два').exists())
        self.send('Отмени изменения')
        self.assertFalse((self.root/'Макет').exists())
        self.assertTrue(path.exists())

    def test_compound_report_and_comparison(self):
        for d in ['Копия-01','Копия-02']:
            path=self.root/d
            path.mkdir()
            (path/'doc.pdf').write_bytes(d.encode())
            (path/'same.txt').write_text('видимый текст')
        (path/'Линия.md').write_text('Документ номер 1234')
        report=self.send('Найди все PDF в тестовой папке и создай текстовый список их названий')
        self.assertIn('файлов · 2',report)
        dest=self.root/'Список файлов.txt'
        self.assertEqual(dest.read_text().splitlines(),['Копия-01/doc.pdf','Копия-02/doc.pdf'])
        self.send('Найди все PDF только здесь и создай список названий')
        self.assertNotEqual(self.engine.outcome,'ok')
        dest.unlink()
        report=self.send('Найди две похожие папки в тестовом каталоге и объясни различия')
        self.assertIn('Разное содержимое · doc.pdf',report)
        self.assertIn('Линия.md',report)
        self.assertIn('Одинаковых файлов · 1',report)
        t=(datetime.now()-timedelta(days=1)).timestamp()
        for file in self.root.glob('*/*.txt'):
            os.utime(file,(t,t))
        with patch.object(self.engine,'start',return_value=None),patch(
                'luna.tools.complete',return_value='Краткий ответ') as model:
            report=self.send('Найди последний изменённый текстовый документ в тестовой папке, прочитай и кратко перескажи')
            self.assertIn('Линия.md',report)
            self.assertEqual(model.call_args.args[2][-1]['content'],'Документ номер 1234')

    def test_safety_when_access_changes(self):
        path=self.create()
        def deny(*_):
            self.engine.access.settings().setValue('preset','read')
            return True
        self.engine.approve.side_effect=deny
        self.send('Создай его копию')
        self.assertEqual(self.engine.outcome,'forbidden')
        self.assertEqual(list(path.parent.iterdir()),[path])

    def test_refuse_changed_report_and_wrong_copy(self):
        path=self.create()
        (self.root/'А').mkdir()
        self.send('Перемести копию в папку А')
        self.assertTrue(path.exists())
        pdf=self.root/'file.pdf'
        pdf.touch()
        def mutate(*_):
            pdf.write_bytes(b'changed')
            return True
        self.engine.approve.side_effect=mutate
        self.send('Найди все PDF только здесь и создай список названий')
        self.assertFalse((self.root/'Список файлов.txt').exists())

    def test_extract_empty_directories(self):
        with ZipFile(self.root/'Архив.zip','w') as archive:
            archive.mkdir('Пусто/')
        self.send('Распакуй Архив.zip')
        self.assertTrue((self.root/'Архив/Пусто').is_dir())
        self.send('Отмени изменения')
        self.assertFalse((self.root/'Архив').exists())
        self.assertTrue((self.root/'Архив.zip').is_file())

    def test_explicit_stop_keeps_undo_and_path_needs_grant(self):
        path=self.create()
        self.engine.access.set_rule('list','deny','luna',self.root)
        answer=self.send('Куда я сохранил тот документ, который только что делал?')
        self.assertNotIn(str(path),answer)
        self.assertEqual(self.engine.outcome,'forbidden')
        self.engine.access.set_rule('list','remove','luna',self.root)
        self.send('Заархивируй эту папку')
        archive=self.root/'Опыты.zip'
        self.assertTrue(archive.exists())
        self.send('Стоп')
        self.send('Отмени последнее действие')
        self.assertFalse(archive.exists())
        self.assertTrue(path.exists())
