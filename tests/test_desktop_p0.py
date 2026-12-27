import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from benchmarks.desktop_p0 import FILES, QUESTIONS, setup, populate, ask, Engine
from luna.desktop import route
from luna.vision import screen_intent
from luna.selection import position

PDF = '\n'.join(FILES[i] for i in (1,6,10))

class Inventory(unittest.TestCase):
    def test_explicit_snapshot(self):
        for i in range(13,201):
            (self.d/f'item{i}.pdf').touch()
        lines = self.query('Покажи все PDF на рабочем столе').splitlines()
        self.assertEqual(len(lines),191)
        self.assertEqual(lines[-1],'item200.pdf')
        self.query('Какие файлы на моём рабочем столе?')
        self.assertEqual(self.query('седьмой из твоего списка'),FILES[6])
        (self.d/'aaa.txt').touch()
        self.assertEqual(self.query('седьмой из твоего списка'),FILES[6])
        self.assertEqual(self.query('назови седьмой файл сейчас по имени'),FILES[5])
        self.assertIn('расположени',self.query('назови седьмой значок слева направо по рядам'))

    def test_expand_once(self):
        (self.d/'item13').touch()
        self.e.access.revoke()
        self.e.approve.return_value = True
        self.query('Какие файлы на рабочем столе?')
        self.query('Покажи все')
        self.assertEqual(self.query('седьмой из них'),FILES[6])
        self.e.approve.assert_called_once()

    def test_dispute(self):
        (self.d/'Project 90 Day').mkdir()
        self.query(QUESTIONS[3])
        self.assertIn('Уточни',self.query('А разве там не папка project 90day?'))
        answer = self.query('А разве там не папка project 90 day?')
        self.assertIn('Project 90 Day — папка',answer)
        for i in [6,7,8]:
            self.assertIn(f'{i}. Файл · {FILES[i-1]}',answer)
        self.assertIn('Какой список',ask(self.e,'А разве там не папка project 90 day?',chat=55)[0])

    def test_preview_total(self):
        for name in FILES:
            (self.d/name).unlink()
        for n in (0,1,5,6,7,12,13,30,40,101,200,12):
            for file in self.d.glob('entry*'):
                file.unlink()
            names = [f'entry{i}.txt' for i in range(1,n+1)]
            for name in reversed(names):
                (self.d/name).touch()
            answer = self.query('какие есть файлы на моем рабочем столе?')
            if n>12:
                self.assertIn(f'Показаны 5 из {n}',answer)
                self.assertEqual(self.query('Покажи все').splitlines(),names)
                self.assertEqual(self.query("седьмой из них"),names[6])
            self.assertEqual(self.query(QUESTIONS[3]),names[6] if n>=7 else f'Такого номера нет. Всего в списке — {n}.')

    def test_order_scope(self):
        for word in ('моём ','моем ',''):
            self.e.name_order.clear()
            self.assertIn('расположению',self.query(f'Назови седьмой файл на {word}рабочем столе'))
            self.assertEqual(self.query('по имени'),FILES[6])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)/'Рабочий стол'
        self.d.mkdir()
        self.e = Engine(self.d.parent)
        self.addCleanup(self.e.close)
        setup(self.e,self.d)
        populate(self.d)
        for target in ('luna.vision.screen_answer','luna.file_tools.snapshot','luna.tools.complete'):
            guard=patch(target,side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)

    def query(self,q,**kw):
        return ask(self.e,q,**kw)[0]

    def test_dialog(self):
        self.assertEqual(position(QUESTIONS[2]),slice(6,7))
        for chat,history in enumerate(((),[('user','как дела'),('assistant','Хорошо','')],
                [('user','Что видно?'),('assistant','Окно','Источник · Снимок экрана · OCR')]),1):
            for q,value in zip(QUESTIONS,(PDF,'4','Считать по имени? По расположению значков пока определить не могу.')):
                self.assertEqual(route(q),('inventory',''))
                self.assertFalse(screen_intent(q))
                self.assertEqual(self.query(q,history=history,chat=chat),value)
            self.assertEqual(self.query('По имени',chat=chat),FILES[6])
            self.assertEqual(self.query(QUESTIONS[2],chat=chat),FILES[6])
        self.assertIn('Считать',self.query(QUESTIONS[2],chat=7))
        self.assertIn('расположение',self.query('по расположению',chat=7))

    def test_visual(self):
        for q in ('Какие PDF видны сейчас в правом верхнем углу экрана?', 'Какие PDF видны справа?'):
            self.assertIsNone(route(q))
            self.assertEqual(screen_intent(q),'single')
            self.assertIn('Без экрана',self.query('Без экрана '+q))
        self.assertEqual(route('Какие приложения открыты?')[0],'windows')

    def test_units(self):
        for pattern in ('txt файлов','.TXT','*.txt','TXT-файлов','Txt'):
            self.assertEqual(self.query(f'сколько {pattern} на рабочем столе, только число'),'4')
        for pattern in ('PDF','.pdf','pdf-файлы','PDF файлы'):
            self.assertEqual(self.query('Назови только '+pattern),PDF)
        for q,expected in [
            ('сколько файлов на рабочем столе','12'),
            ('сколько txt в папке Archive','1'),
            ('сколько txt на рабочем столе включая подпапки','5'),
            ('сколько pdf во всех вложенных папках','4'),
            ('сколько txt на рабочем столе без подпапок','4'),
            ('второй PDF по имени',FILES[6]),('седьмой TXT по имени','Такого номера нет. Всего в списке — 4.'),
            ('Назови третий файл по имени на рабочем столе',FILES[2]),
            ('Назови седьмой файл с конца по имени на рабочем столе',FILES[5]),
            ('Назови первую папку по имени на рабочем столе','Archive/'),
            ('Назови первый объект по имени на рабочем столе','Archive/')]:
            self.assertEqual(self.query(q),expected,q)
        with self.assertRaisesRegex(ValueError,'подпапки'):
            self.query('сколько txt включая подпапки без подпапок')

    def test_policy(self):
        for name in ('.secret.txt','unsafe\nname.txt','без расширения','app.desktop','file.txt.zip'):
            (self.d/name).touch()
        os.mkfifo(self.d/'pipe.txt')
        (self.d/'broken.txt').symlink_to('missing')
        (self.d/'out.txt').symlink_to(self.d.parent)
        os.link(self.d/FILES[0],self.d/'other.txt')
        for _ in range(2):
            self.assertEqual(self.query(QUESTIONS[1]),'3')
            self.assertGreaterEqual(self.e.desktop.inventory.trace['unsafe'],7)

    def test_bounds(self):
        for name in FILES:
            (self.d/name).unlink()
        n=0
        for size in (0,1,6,7,8,13,104):
            while n<size:
                n+=1
                (self.d/f'i{n}.txt').touch()
            self.assertEqual(self.query(QUESTIONS[1]),str(n))
            self.assertEqual(self.query(QUESTIONS[3]),'i7.txt' if n>=7 else f'Такого номера нет. Всего в списке — {n}.')
        self.query('Какие файлы на рабочем столе?')
        with self.assertRaisesRegex(ValueError,'полн'):
            self.query('седьмой из них')
        self.assertEqual(self.query('Покажи нумерованный список файлов по имени').splitlines()[6],'7. i7.txt')
        self.assertEqual(self.query('седьмой из них'),'i7.txt')

    def test_permutations_and_mutation(self):
        for seed in range(20):
            d=self.d.parent/str(seed)
            d.mkdir()
            populate(d,seed)
            self.e.tool_root=str(d)
            self.e.desktop.inventory.root=d
            self.e.access.grant(d,['list'])
            self.assertEqual(self.query(QUESTIONS[3]),FILES[6])
            (d/'item0.md').touch()
            self.assertEqual(self.query(QUESTIONS[3]),FILES[5])
            (d/'item8.txt').rename(d/'item8.pdf')
            self.assertEqual(self.query(QUESTIONS[1]),'3')
            self.assertEqual(self.query('сколько PDF'),'4')

    def test_references(self):
        self.assertEqual(self.query(QUESTIONS[1]),'4')
        self.assertEqual(self.query('Второй из этих TXT'),FILES[2])
        self.assertIn('4',self.query('Седьмой из этих TXT'))
        self.query('Навык файлы рабочего стола')
        self.assertEqual(self.query('второй из них'),FILES[1])
        self.assertIn('или',self.query('Сколько TXT, только число и назови имена'))
        (self.d/'Archive/new.txt').touch()
        self.assertEqual(self.query(QUESTIONS[1]),'4')
        (self.d/FILES[0]).unlink()
        self.assertEqual(self.query(QUESTIONS[3]),FILES[7])

    def test_invalid_positions(self):
        for n in ('-2','0','5001'):
            with self.assertRaises(ValueError):
                self.query(f'Назови {n} файл по имени на рабочем столе')
        self.assertIn('номер',self.query('На рабочем столе файл номер'))

    def test_ties(self):
        for name in ('Ё-1.txt','е 2.txt','a01.txt','a1.txt','A1.txt','ß.txt','ss.txt'):
            (self.d/name).touch()
        result=self.query('Покажи все файлы на рабочем столе').splitlines()
        self.assertEqual(result[:3],['A1.txt','a01.txt','a1.txt'])
        self.assertLess(result.index('ss.txt'),result.index('ß.txt'))

    def test_rights(self):
        allowed=self.e.access.allows
        with patch.object(self.e.access,'allows',lambda r,a:a=='list_directory' and allowed(r,a)):
            self.assertEqual(self.query(QUESTIONS[1]),'4')
            with self.assertRaises(ValueError):
                self.query(QUESTIONS[1]+' включая подпапки')
        self.e.access.revoke()
        self.e.approve.return_value=True
        self.assertEqual(self.query(QUESTIONS[0]),PDF)
        self.assertEqual(self.query('второй из них'),FILES[6])
        self.e.access.revoke()
        with self.assertRaises(ValueError):
            self.query('второй из них')
        self.e.tool_root=str(self.d.parent)
        with self.assertRaises(ValueError):
            self.query(QUESTIONS[0])

    def test_depth_limit_and_permissions(self):
        sub=self.d/'Archive'
        sub.chmod(0)
        try:
            self.assertEqual(self.query(QUESTIONS[1]),'4')
            self.assertIn('доступ',self.query(QUESTIONS[1]+' включая подпапки'))
        finally:
            sub.chmod(0o700)
        self.d.chmod(0)
        try:
            with self.assertRaises(ValueError):
                self.query(QUESTIONS[1])
        finally:
            self.d.chmod(0o700)
        (sub/'a/b/c/d/e/f/g/h/i').mkdir(parents=True)
        self.assertIn('глубина',self.query(QUESTIONS[1]+' включая подпапки'))
        for i in range(5001):
            (sub/str(i)).touch()
        self.assertEqual(self.query(QUESTIONS[1]),'4')
        self.assertIn('неполный',self.query(QUESTIONS[1]+' включая подпапки'))

    def test_races(self):
        real=os.stat
        for mode in ('error','change'):
            def race(path,*args,**kw):
                if path==FILES[0]:
                    if mode=='error':
                        raise OSError
                    (self.d/'insert.txt').touch()
                return real(path,*args,**kw)
            with patch('os.stat',race):
                self.assertIn('неполный',self.query(QUESTIONS[1]))
        counter=iter(range(99))
        with self.assertRaises(InterruptedError):
            self.query(QUESTIONS[0],cancel=lambda:next(counter)>5)
        self.assertEqual(self.query(QUESTIONS[0]),PDF)
        (self.d/FILES[6]).unlink()
        with patch('luna.cards.open_document',side_effect=AssertionError),self.assertRaises(ValueError):
            self.query('Открой второй из них')
