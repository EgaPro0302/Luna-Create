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
