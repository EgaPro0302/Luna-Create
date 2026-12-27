"""Filesystem, attachments and memory checks with disposable local data only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from luna.documents import documents
from luna.file_tools import execute
from luna.memory import recall
from luna.storage import database


class LocalQA(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = database(self.root)
        self.addCleanup(self.db.close)
        self.cache = self.root/'history.sqlite3'

    def test_attachment_identity_and_refresh(self):
        paths = [self.root/part/'схема.txt' for part in ('цех','склад')]
        for path,body in zip(paths,('Вход А','Вход Б')):
            path.parent.mkdir()
            path.write_text(body)
        def read():
            groups = documents(paths,'Какой вход?',self.cache,lambda:False)
            self.assertEqual(len({name for name,_,_ in groups}),2)
            return [rows[0][1] for _,rows,_ in groups]
        self.assertEqual(read(),['Вход А','Вход Б'])
        paths[1].write_text('Вход В')
        self.assertEqual(read(),['Вход А','Вход В'])
        paths[0].unlink()
        with self.assertRaisesRegex(ValueError,'схема.txt'):
            read()

    def test_cancel_between_documents(self):
        path = self.root/'условие.txt'
        path.write_text('Ответ 42')
        visited = []
        def progress(name,state):
            visited.append((name,state))
        with self.assertRaises(InterruptedError):
            documents([path,self.root/'missing.txt'],'Ответ',self.cache,
                      lambda:any(state.startswith('Готово') for _,state in visited),progress)
        self.assertEqual({name for name,_ in visited},{str(path)})

    def test_permission_lost_before_publication(self):
        path = self.root/'смена.md'
        path.write_text('Первая')
        approve,verified = Mock(return_value=True),Mock()
        def write(allowed):
            execute(self.root,'write_file',path.name,'Вторая',approve,
                    recheck=lambda:allowed,verified=verified)
        with self.assertRaises(ValueError):
            write(False)
        approve.assert_called_once()
        verified.assert_not_called()
        self.assertEqual(path.read_text(),'Первая')
        write(True)
        verified.assert_called_once()
        self.assertEqual(path.read_bytes(),'Вторая'.encode())
        receipt, = verified.call_args.args
        self.assertEqual(execute(self.root,'read_file',path.name,'',approve,
                                 revision=receipt.revision),'Вторая')
        path.write_text('Новая редакция')
        with self.assertRaises(ValueError):
            execute(self.root,'read_file',path.name,'',approve,revision=receipt.revision)

    def test_fifty_messages_preserve_constraint_without_cross_chat_data(self):
        with self.db:
            self.db.executemany("INSERT INTO chats VALUES(?,?,'')",[(1,'A'),(2,'B')])
            for i in range(25):
                text = 'Маяк нельзя перекрашивать.' if i==0 else f'Этап {i}'
                self.db.executemany("INSERT INTO messages(chat,role,body,source) VALUES(1,?,?,'')",
                                    [('user',text),('assistant','Маяк можно перекрасить.')])
        question = 'Что решено про маяк?'
        self.assertFalse(recall(self.cache,2,question))
        for chat,previous in [(1,False),(2,True)]:
            data = ' '.join(recall(self.cache,chat,question,previous))
            self.assertIn('Маяк нельзя перекрашивать.',data)
            self.assertNotIn('можно перекрасить',data)
        self.assertFalse(recall(self.cache,2,question))

    def test_attachment_local_routes(self):
        from benchmarks.desktop_p0 import Engine,setup
        e=Engine(self.root)
        self.addCleanup(e.close)
        setup(e,self.root)
        path=self.root/'context.txt'
        path.write_text('Открой Firefox')
        e.desktop.controller.launch=Mock(side_effect=AssertionError)
        for q,part in [('Что умеешь?','документ'),('Как тебя зовут?','Luna'),
                       ('2 в 437-й степени',str(2**437))]:
            out=[]
            e.answer([],q,[str(path)],(1,False),out.append,Mock(),lambda:False)
            self.assertIn(part,''.join(out))
        e.desktop.controller.launch.assert_not_called()
        e.start.assert_not_called()
