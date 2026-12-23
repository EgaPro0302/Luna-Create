import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from luna.access import Access
from luna.desktop import DesktopAgent
from luna.engine import Engine
from luna.tools import perform


class FileDialogue(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.root = folder/'files'
        self.root.mkdir()
        self.e = e = Engine(folder)
        self.addCleanup(e.close)
        e.access = Access(folder)
        e.access.grant(self.root)
        e.tool_root = str(self.root)
        e.approve = lambda *_: False
        e.desktop = DesktopAgent(e)
        e.desktop.inventory.root = self.root

    def act(self, q):
        perform(self.e,None,q,1,lambda _:None,lambda *_:None,lambda:False)

    def test_write(self):
        path = self.root/'test.md'
        with patch('luna.structure.generate',return_value='Идут дожди\nПлывут туманы'):
            self.act('Создай файл test.md и запиши туда стих из двух строк о дожде')
        self.assertEqual(path.read_text(),'Идут дожди\nПлывут туманы')
        path.chmod(0o640)
        with self.assertRaises(ValueError):
            self.act('Замени его содержимое на «другое».')
        self.assertEqual(path.read_text(),'Идут дожди\nПлывут туманы')

    def test_literal(self):
        path = self.root/'log.txt'
        self.act('Создай файл log.txt и запиши дословно «  стих из 8 строк\n »')
        self.assertEqual(path.read_bytes(),'  стих из 8 строк\n '.encode())
        self.act('Замени его содержимое на «Да\n».')
        self.act('Добавь отдельной строкой «Нет», но пока не открывай.')
        self.assertEqual(path.read_bytes(),'Да\nНет'.encode())

    def test_invalid(self):
        with patch('luna.structure.generate',return_value='Зима\nЗима'),self.assertRaises(ValueError):
            self.act('Создай файл snow.txt и запиши туда стих из двух строк о зиме')
        self.assertFalse((self.root/'snow.txt').exists())

    def ask(self,q,chat=1):
        out=[]
        self.e.answer([],q,[],(chat,False),out.append,lambda _:None,lambda:False)
        return ''.join(out)

    def test_order(self):
        (self.root/'00').mkdir()
        for i in reversed(range(101)):
            (self.root/f'{i:03}.txt').touch()
        first = self.ask('Какие файлы у меня на рабочем столе?')
        self.assertNotIn(' Б',first)
        self.assertNotIn('00/',first)
        self.assertEqual(self.ask('Назови самый первый файл, только название.'),'000.txt')
        self.assertEqual(self.ask('А теперь первые три, каждый с новой строки.'),'000.txt\n001.txt\n002.txt')
        with self.assertRaises(ValueError):
            self.ask('Назови первый файл',2)
        (self.root/'001.txt').write_text('changed')
        with self.assertRaises(ValueError):
            self.ask('Что во втором?')
        self.e.access.revoke()
        with self.assertRaises(ValueError):
            self.ask('Назови первый файл')
