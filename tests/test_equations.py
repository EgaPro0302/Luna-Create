from unittest import TestCase
from fractions import Fraction
from luna.arithmetic import answer
from luna.equations import solve
from luna.quantitative import parse,evaluate


class Equations(TestCase):
    def test_linear(self):
        for a in range(-7,9):
            if a:
                for b in (-31,-2,0,6,29):
                    self.assertEqual(answer(f'Реши уравнение {a}x+{b} = 5. Только ответ.'),str(Fraction(5-b,a)))
        self.assertEqual(answer('Найди х: 2(х - 5) = х/3 + 10'), 'x = 12')
        self.assertEqual(answer('3x - 1 = 0,5'), 'x = 1/2')
        self.assertEqual(answer('2x = 2x + 1'),'Решений нет.')
        self.assertIn('любое',answer('2x = 2x'))
        self.assertEqual(answer('Реши x = 42'),'x = 42')

    def test_quadratic_with_substitution(self):
        self.assertEqual(answer('Реши уравнение x² - 5x + 6 = 0'),'x₁ = 2, x₂ = 3')
        self.assertEqual(answer('(2x-1)(x+2)=0. Только ответ'),'-2, 1/2')
        self.assertEqual(answer('x^2 + 4x = -4'),'x = -2')
        self.assertIn('Действительных',answer('x^2=-2'))
        for a in range(-3,4):
            for b in range(a,4):
                roots=', '.join(map(str,sorted({a,b})))
                self.assertEqual(solve(f'(x-{a})*(x-{b})=0',True),roots)

    def test_unsupported_and_actions_fall_through(self):
        for q in ('x = 42','Реши x+y=0','Реши x^2=2','1/x=3','x+x=1=3','x^100=2','x^3=2',
                  'Найди x: x + 4 = open(2)','1/2x=1','x=2 запиши в файл','Объясни 2x=4',
                  'Сохрани решение 2x = 42', 'Реши: x/0=9', 'Реши уравнение 2x=3. Покажи решение.',
                  'Реши x^2 - 1000 - (1/0) = 1', 'x=3; import sys', '2x='+'9'*221):
            self.assertIsNone(answer(q),q)

    def test_sequential_rates(self):
        self.assertEqual(answer('Увеличь 200 на 25%, затем уменьши на 20%. Дай только число.'),'200')
        self.assertEqual(answer('Снизь 100 на 12,5% и повысь на 10%. Только ответ'),'96,25')
        self.assertEqual(answer('Повысь 100 на 0.1%. Только число'),'100,1')
        self.assertIsNone(answer('Уменьши 200 на 25% и сохрани в файл'))
        self.assertIsNone(answer('Увеличь 5 на 10%, затем сделай снимок'))

    def test_percent_conversions_derive_only_from_question(self):
        p=parse('Пальто стоило 950 рублей. Сделали скидку 10%. Сколько теперь стоит? Только число.')
        for expression in ('950*0.9','950*(1-0.1)','950-950*10/100'):
            self.assertEqual(evaluate(p,expression),'855')
        for bad in ('950*0.8','950*1.2','950-10','950*0.9+15','0.9+1','100+10'):
            self.assertIsNone(evaluate(p,bad))
        self.assertIsNone(parse('Сколько процентов прибавят за 55 дней? Только число.'))
