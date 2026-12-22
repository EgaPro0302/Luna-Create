from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from luna.file_tools import execute
from luna.tools import plan


class FileTools(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.approve = Mock(return_value=True)

    def call(self, tool, path, value=''):
        return execute(self.root,tool,path,value,self.approve)

    def test_cycle(self):
        self.call('create_directory','Projects')
        self.call('create_file','a.txt','Первый')
        self.assertEqual(self.call('read_file','a.txt'),'Первый')
        self.call('write_file','a.txt','Hello')
        self.call('append_file','a.txt',', Egor')
        self.call('move_file','a.txt','Projects/a.txt')
        self.call('rename_file','Projects/a.txt','B.txt')
        self.assertEqual(self.call('read_file','Projects/B.txt'),'Hello, Egor')
        self.assertEqual(self.call('search_files','.','*.TXT'),'Projects/B.txt')
        self.assertIn('Projects/',self.call('list_directory','.'))

    def test_denial_and_collision(self):
        for name in ['a.txt','b.txt']:
            self.call('create_file',name,name)
        with self.assertRaises(FileExistsError):
            self.call('move_file','a.txt','b.txt')
        with self.assertRaises(FileExistsError):
            self.call('create_file','a.txt','new')
        self.approve.return_value = False
        for action in ('write_file','append_file','read_file','rename_file'):
            with self.assertRaisesRegex(ValueError,'отменено'):
                self.call(action,'a.txt','x.txt')
        self.assertEqual((self.root/'a.txt').read_text(),'a.txt')

    def test_paths(self):
        (self.root/'link').symlink_to(self.root.parent)
        (self.root/'link.txt').symlink_to(self.root/'real.txt')
        (self.root/'real.txt').write_text('safe')
        for path in ['../bad.txt','/tmp/bad.txt','a/../b.txt','link/a.txt','link.txt','.config/x.txt']:
            with self.assertRaises((OSError,ValueError)):
                self.call('write_file',path,'bad')
        for dest in ['../out.txt','link/out.txt','start.desktop']:
            with self.assertRaises((OSError,ValueError)):
                self.call('move_file','real.txt',dest)
        self.assertEqual((self.root/'real.txt').read_text(),'safe')
        with self.assertRaises(ValueError):
            self.call('delete_file','real.txt')

    def test_formats(self):
        for ext,data in [('md','# Title'),('log','Info'),('json','{"id":42}')]:
            self.call('create_file','x.'+ext,data)
            self.assertEqual(self.call('read_file','x.'+ext),data)
        from docx import Document
        doc = Document()
        doc.add_paragraph('Luna')
        doc.save(self.root/'d.docx')
        self.assertEqual(self.call('read_file','d.docx'),'Luna')

    def test_invalid_model_response(self):
        from unittest.mock import patch
        for response in ['{}','[]','{"tool":"shell","path":"a","value":""}','invalid']:
            with patch('luna.tools.complete',return_value=response), self.assertRaises(ValueError):
                plan(None,'test','hi')

    def test_change_during_confirmation(self):
        self.call('create_directory','Projects')
        self.call('create_file','Projects/test.txt','initial')

        def replace_directory(*_):
            (self.root/'Projects').rename(self.root/'old')
            (self.root/'Projects').mkdir()
            return True

        self.approve.side_effect = replace_directory
        with self.assertRaisesRegex(ValueError,'Папка изменилась'):
            self.call('write_file','Projects/test.txt','edit')
        self.assertEqual((self.root/'old/test.txt').read_text(),'initial')
        self.assertFalse((self.root/'Projects/test.txt').exists())

    def test_hardlink(self):
        self.call('create_file','a.txt','unchanged')
        (self.root/'b.txt').hardlink_to(self.root/'a.txt')
        with self.assertRaises(ValueError):
            self.call('write_file','b.txt','new')
        self.assertEqual((self.root/'a.txt').read_text(),'unchanged')
