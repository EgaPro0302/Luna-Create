from pathlib import Path
import tempfile,unittest,sqlite3
from contextlib import closing
from luna.storage import database
from luna.backups import backup,restore
from luna.provenance import revision,scoped
from luna.memory import recall


class Reliability(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/'history.sqlite3'

    def test_backup(self):
        with closing(database(self.root)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'Искра','')")
            db.execute('PRAGMA user_version=1')
        with closing(database(self.root)) as db:
            self.assertTrue((self.root/'backups/before-0.2.sqlite3').exists())
            copy=backup(self.root)
            with db:
                db.execute("UPDATE chats SET title='Другое'")
        broken=self.root/'bad'
        broken.write_bytes(b'bad')
        with self.assertRaises(sqlite3.DatabaseError):
            restore(self.root,broken)
        with closing(database(self.root)) as db:
            self.assertEqual(db.execute('SELECT title FROM chats').fetchone()[0],'Другое')
        restore(self.root,copy)
        with closing(database(self.root)) as db:
            self.assertEqual(db.execute('SELECT title FROM chats').fetchone()[0],'Искра')

    def test_revisions(self):
        path=self.root/'file.txt'
        path.write_text('едем')
        scope=revision([path])
        pair=[('user','Привет',''),('assistant','Привет','')]
        rows=pair+[('user','Код?','file.txt'),('assistant','MARKER','file.txt',{'files':scope})]
        self.assertEqual(len(scoped(rows,scope)),4)
        path.write_text('идём')
        self.assertEqual(scoped(rows,revision([path])),pair)
        self.assertEqual(scoped(rows,{}),pair)

    def test_isolated_digest(self):
        with closing(database(self.root)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'a','')")
            for _ in range(7):
                db.execute("INSERT INTO messages VALUES(NULL,1,'user','MARKER','file.txt')")
        self.assertEqual(recall(self.path,2,'MARKER'),[])

    def test_hybrid(self):
        from luna.documents import ranked
        cache = self.root/'docs.db'
        for suffix in ('md','txt'):
            path=self.root/('данные.'+suffix)
            path.write_text('Ремонт склада.\n'*60+'Поезд прибывает на станцию в 05:14\n'+'Продажи товаров.\n'*70)
            for _ in range(2):
                result,n=ranked(path,'Во сколько человек окажется на вокзале?',cache)
                self.assertIn('05:14',result[0][1])
        with closing(sqlite3.connect(cache)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM vectors').fetchone()[0],2)

    def test_explicit_scope(self):
        from luna.provenance import focus
        paths=['билет.pdf','проект.txt','код.docx']
        for q in ('Код в TXT?', 'Только проект.txt'):
            self.assertEqual(focus(paths,q),[paths[1]])
        self.assertEqual(focus(paths,'Что в новом документе?'),paths[-1:])
        self.assertEqual(focus(paths,'Сравни TXT с остальными'),paths)
        self.assertEqual(focus(paths,'Коды?'),paths)

    def test_restore_command_and_lock(self):
        import subprocess,os
        from PySide6.QtCore import QLockFile
        root=self.root/'Luna'
        with closing(database(root)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'До','')")
        copy=backup(root)
        with closing(database(root)) as db,db:
            db.execute("UPDATE chats SET title='После'")
        lock=QLockFile(str(root/'luna.lock'))
        self.assertTrue(lock.tryLock(0))
        cmd=['bash','restore.sh',str(copy)]
        env=dict(os.environ,XDG_DATA_HOME=str(self.root))
        result=subprocess.run(cmd,capture_output=True,env=env)
        self.assertNotEqual(result.returncode,0)
        lock.unlock()
        subprocess.run(cmd,check=True,capture_output=True,env=env)
        with closing(database(root)) as db:
            self.assertEqual(db.execute('SELECT title FROM chats').fetchone()[0],'До')

    def test_partial_ocr(self):
        from unittest.mock import patch
        from luna.documents import ranked
        file=self.root/'mixed.pdf'
        file.touch()
        with patch('luna.pdf_reader.pages',return_value=iter([('стр. 1 (OCR)','[OCR не распознал страницу. Проверь оригинал.]'),
                                                              ('стр. 2','Текст')])):
            rows,_=ranked(file,'Текст')
        self.assertIn('OCR без текста на стр. 1',rows[0][0])
        self.assertEqual('Текст',rows[0][1])
