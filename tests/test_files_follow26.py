"""Fresh inputs only, local temporary directories, no model or real desktop."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

from benchmarks.desktop_p0 import Engine, setup, ask

class Follow(TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(TemporaryDirectory()))
        self.root=self.home/'Временная область'
        self.root.mkdir()
        self.engine=Engine(self.home)
        self.addCleanup(self.engine.close)
        setup(self.engine,self.root)
        self.engine.access.grant(self.root)
        self.opening=self.enterContext(patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)))

    def send(self,q,chat=1):
        return ask(self.engine,q,chat=chat)[0]

    def test_pinned_inventory(self):
        for i in [3,6,9]:
            (self.root/f'запись {i}.txt').write_text(f'Текст {i}')
        self.send('Какие файлы на рабочем столе?')
        (self.root/'запись 1.txt').touch()
        (self.root/'запись 9.txt').unlink()
        with patch.object(self.engine.desktop.inventory,'list',side_effect=AssertionError('unexpected rescan')):
            self.assertEqual(self.send('второй из них'),'запись 6.txt')
            self.assertEqual(self.send('прочитай второй из них'),'Текст 6')
            self.send('открой второй из списка')
            self.assertEqual(self.opening.call_args.args[1],[str(self.root/'запись 6.txt')])
            (self.root/'запись 6.txt').write_text('замена')
            with self.assertRaises(ValueError):
                self.send('открой второй из них')
            self.opening.assert_called_once()

    def test_ranked_content(self):
        for i in range(3):
            (self.root/f'дневник {i}.txt').write_text(f'личный журнал {i}')
        result=self.send('Поищи документы с текстом журнал')
        self.assertIn('дневник 1.txt',result)
        self.assertNotIn('?',result)
        (self.root/'а.txt').write_text('личный журнал 4')
        for q in ['Прочти второй документ','Покажи содержимое 2-го из них','Что во втором из списка?',
                  'Прочитай второй из найденных файлов','прочитай его']:
            with self.subTest(q=q):
                self.assertEqual(self.send(q),'личный журнал 1')
        self.engine.start.assert_not_called()
        self.opening.assert_not_called()
        (self.root/'дневник 1.txt').write_text('Подмена')
        self.assertIn('изменился',self.send('Прочитай второй'))
        self.assertNotEqual(self.engine.outcome,'ok')

    def test_another_scope_and_revocation(self):
        other=self.home/'Другая область'
        other.mkdir()
        (other/'Тема.md').write_text('Из другого каталога')
        self.engine.access.set_rule('list','allow','luna',other)
        self.send('Найди файлы Тема')
        self.assertIn('чтение',self.send('Прочитай первый'))
        self.engine.access.set_rule('read','once','luna',other)
        self.assertEqual(self.send('Прочитай первый'), 'Из другого каталога')
        self.assertIn('чтение',self.send('Прочитай первый'))
        self.assertEqual(self.engine.tool_root,str(self.root))
        self.engine.access.set_rule('list','deny','luna',other)
        self.assertIn('Нет разрешения',self.send('первый'))
        self.opening.assert_not_called()

    def test_pages(self):
        for i in range(70):
            (self.root/f'эскиз {i+1}.md').write_text(str(i+1))
        first=self.send('Найди файлы формата MD')
        self.assertIn('50 из 70',first)
        self.assertNotIn('эскиз 51.md',first)
        self.assertIn('номера',self.send('Прочитай 51-й'))
        (self.root/'эскиз 0.md').touch()
        more=self.send('Покажи ещё')
        self.assertIn('эскиз 51.md',more)
        self.assertNotIn('эскиз 50.md',more)
        self.assertEqual(self.send('Прочитай 51-й'),'51')
        self.assertEqual(self.send('сколько найдено'),'70')

    def test_document_search_and_dates(self):
        from docx import Document
        doc=Document()
        doc.add_paragraph('Тёплый берег')
        doc.save(self.root/'Словарь.docx')
        target=self.root/'запись.txt'
        target.write_bytes('Тёплый берег'.encode('cp1251'))
        t=(datetime.now()-timedelta(days=1)).timestamp()
        os.utime(target,(t,t))
        result=self.send('Найди документы по содержимому берег')
        self.assertIn('Словарь.docx',result)
        self.assertIn('запись.txt',result)
        result=self.send('Найди документы за вчера')
        self.assertNotIn('Словарь.docx',result)
        self.assertIn('запись.txt',result)
        self.assertIn('дату',self.send('Найди файлы за 32.11.2025'))

    def test_scoped_name_inside_quotes(self):
        title='Фото в папке Лес.txt'
        (self.root/title).write_text('Смотри на рабочем столе')
        other=self.home/'Вне области'
        other.mkdir()
        (other/title).touch()
        self.engine.access.set_rule('list','allow','luna',other)
        for q in [f'Найди файлы «{title}» только здесь',
                  f'Найди файлы в этой папке «{title}»',
                  'Найди файлы с текстом «на рабочем столе» только здесь']:
            reply=self.send(q)
            self.assertIn(title,reply)
            self.assertNotIn(str(other),reply)
        self.opening.assert_not_called()

    def test_folder_and_policy_change(self):
        target=self.root/'Расчёты'
        target.mkdir()
        self.send('Найди папки Расчёты')
        self.engine.approve.return_value=True
        self.send('Открой первую')
        self.opening.assert_called_once_with('/usr/bin/dolphin',[str(target)])
        self.engine.approve.side_effect=lambda *_:self.engine.access.settings().setValue('preset','deny') or True
        self.send('Открой первую')
        self.opening.assert_called_once()
        self.assertEqual(self.engine.outcome,'forbidden')
        self.send('Сколько результатов')
        self.assertEqual(self.engine.outcome,'forbidden')

class OperandTests(TestCase):
    def test_literal_names(self):
        from luna.writing import explicit
        from luna.tools import direct_read
        for left,right in [('«','»'),('“','”'),('„','“'),('"','"'),('','')]:
            for ext in ('txt','csv','log','md','json'):
                name='Маяк С-23.'+ext
                token=left+name+right
                self.assertTrue(direct_read(f'Прочти документ {token}'))
                for phrase,kind in [('Замени содержимое документа {} на','write_file'),
                      ('Допиши в конец файла {} с новой строки','append_file'),
                      ('Создай файл {} и напиши туда','create_file')]:
                    payload='«пункт   Z»'
                    self.assertEqual(explicit(phrase.format(token)+' '+payload,'ignored.md'),(kind,name,payload))
        for bad in ['«План.docx"', '../Маяк.log','тема.md и открой Kate','«готово.txt» и прочти x.txt']:
            self.assertIsNone(direct_read('Покажи файл '+bad))
            self.assertIsNone(explicit('Допиши в '+bad+' строку «Тест»','last.txt'))

    def test_filter_order(self):
        from luna.files26 import query
        for key,method in [('по смыслу','semantic'),('с надписью','ocr'),('по названию','name'),
                           ('со словом','text'),('по содержанию','text')]:
            for template in ['{} «Ветер»','«Ветер» {}','«Ветер» {} за вчера','«Ветер» за вчера {}']:
                spec=query('Ищи документы '+template.format(key)+' только здесь')
                self.assertEqual((spec.name,spec.method),('Ветер',method))
            spec=query('Поищи файлы «Руководство '+key+'»')
            self.assertEqual((spec.name,spec.method),('Руководство '+key,'name'))
        with self.assertRaises(ValueError):
            query('Найди файлы по смыслу «Ветер» по имени')

    def test_chat_scope_and_payload_boundaries(self):
        with TemporaryDirectory() as work:
            folder=Path(work)/'Область'
            folder.mkdir()
            engine=Engine(Path(work))
            try:
                setup(engine,folder)
                engine.access.grant(folder)
                path=folder/'файл Лист А.md'
                path.write_text('04')
                other=folder/'Лист А.md'
                other.write_text('05')
                self.assertIn('04',ask(engine,'Прочти документ «файл Лист А.md»')[0])
                ask(engine,'Допиши в него отдельной строкой «Вызови  Kate»')
                self.assertEqual(path.read_text().splitlines(),['04','Вызови  Kate'])
                self.assertEqual(other.read_text(),'05')
                ask(engine,'Назови файлы на рабочем столе по имени')
                (folder/'01.md').touch()
                self.assertIn(other.name,ask(engine,'Назови первый из показанного перечня')[0])
                with self.assertRaises(ValueError):
                    ask(engine,'Назови первый из показанного перечня',chat=401)
            finally:
                engine.close()
