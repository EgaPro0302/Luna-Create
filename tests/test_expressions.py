from unittest import TestCase
from unittest.mock import patch
from luna.expressions import answer
from luna.config import MODEL,LARGER_MODEL
from luna.qwen35 import PROFILE
from luna.engine import Engine


class LiteralQuestions(TestCase):
    def ask(self,code):
        return answer(f'Что вернёт Python для выражения {code}? Только число.')

    def test_integer_operations(self):
        for code,value in [('len(set([1,1,2,3]))','3'),('sum(range(2, 25, 3))','100'),
                           ('max([-2,-4]) % 3','1'),('list(range(2, 15, 4))[-1]','14'),
                           ('abs(min((-2,3)))','2'),('sorted({8,4,3,3})[1]','4'),
                           ('`10 // 3 + len([11,33])`','5'),('sum([])','0'),
                           ('-12 // 5','-3')]:
            self.assertEqual(self.ask(code),value,code)
        self.assertEqual(answer('Что выведет Python: print(sum([3, 4]))? Ответь только числом.'),'7')

    def test_reject_ambiguous_actions_and_large_operations(self):
        for code in ('[1]*10000000','len(range(10**20))','sum(range(2049))','list({1,5})[0]',
                     'print(1)','[1,2][5]', '1/3','min([])','1//0','[1][True]', '0x44.bit_length()',
                     'sum(x for x in range(50))','len([[1]])','[0,1]', 'os.system(1)',
                     'set(x)','open(1)','7'*100, 'len('*14+'[]'+')'*14,'range(0,9,0)'):
            self.assertIsNone(self.ask(code),code)
        for q in ('Что вернёт Python для выражения 2+2? Объясни',
                  'Что вернёт Python для выражения 5? Только число. И сохрани в файл',
                  'Как установить Python?','Выполни Python print(5). Только число'):
            self.assertIsNone(answer(q))

    def test_all_profiles_before_loading(self):
        for model in (MODEL,LARGER_MODEL,PROFILE):
            e=Engine(model=model)
            self.addCleanup(e.close)
            for mode in ('fast','auto'):
                e.thinking=mode
                text=[]
                with patch.object(e,'start',side_effect=AssertionError('unexpected inference')):
                    src=e.answer([], 'Что вернёт Python для выражения len(set([1,1,2,3]))? Ответь только числом.',[],(1,True),
                                 text.append,lambda *_:None,lambda:False)
                self.assertEqual(text,['3'])
                self.assertIn('Python',src)
