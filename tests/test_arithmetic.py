from unittest import TestCase
from luna.arithmetic import answer,calculate

class Exact(TestCase):
    def test_exact(self):
        expected = '354901720847464302026037015570314714039863945648104521621821386318671527399120079749116723981329865996466075003059657194108692201472'
        for question in ('Сколько будет 2 в 437 степени?', '2 в степени 437',
                         'два в четыреста тридцать седьмой степени','2**437','2^437','2⁴³⁷'):
            self.assertEqual(answer(question),'2⁴³⁷ = '+expected)
        self.assertEqual(answer('только ответ: 2^437'),expected)

    def test_precise(self):
        for q,value in [('2^0','1'),('2^10','1024'),('(-2)^4','16'),('-2^4','-16'),
                        ('2^(-3)','1/8'),('0,1+0,2','3/10'),('1/3+1/6','1/2')]:
            self.assertEqual(calculate(q),value)
        for q in ['2^2^1000000','2+','9**999999','0^0','2//4']:
            self.assertIn('Проверь',answer(q))
        self.assertIn('ноль',answer('1/0'))
        for q in ('что было в 1937 году?', 'что значит 2^3 в Python?', '2026-12-26','файл 7'):
            self.assertIsNone(answer(q))

    def test_roots_and_powers(self):
        self.assertEqual(answer('Сколько получится десять в третьей степени?'),'10³ = 1000')
        self.assertEqual(answer('Корень из 144'),'√144 = 12')
        self.assertEqual(answer('Только ответ: √4/9'),'2/3')
        self.assertIn('не выражается',answer('√2'))
        self.assertEqual(answer('Только ответ: 2 в 437-й степени'),str(1<<437))
        self.assertIsNone(answer('открой файл 10^3.txt'))
