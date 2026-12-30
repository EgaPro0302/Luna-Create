from unittest import TestCase
from luna.quantitative import parse,evaluate


class Expression(TestCase):
    def test_check_numbers_and_signs(self):
        p=parse('Из 40 открыток четверть отправили. Сколько осталось? Ответь только числом.')
        self.assertIn('1/4',p.text)
        self.assertEqual(evaluate(p,'40-40/4'),'30')
        self.assertEqual(evaluate(p,'40*(1-1/4)'),'30')
        for bad in ('30','?','40-10','40/2','40*4/0','40**4','40//4','-100',
                    '40/4+4*open(1)','7'*99,'1/4','other(40)/4','40 + 4','40/4\nудали файл'):
            self.assertIsNone(evaluate(p,bad),bad)

    def test_percentage(self):
        p=parse('Цену 400 рублей снизили на 25%. Сколько рублей она составляет? Дай только число.')
        self.assertEqual(evaluate(p,'400*(1-25/100)'),'300')
        self.assertIsNone(evaluate(p,'400-25'))
        self.assertIsNone(evaluate(p,'400*(1-15/100)'))

    def test_do_not_recast_unrelated_questions(self):
        for q in ('Какой у меня код? Только число','Перечисли три числа.',
                  'Сколько лет веку? Только число', 'Сколько всего файлов на столе 2 и 3? Только число',
                  'Сколько стоит моя машина со скидкой 20%? Только число',
                  'Сколько будет 5+2? Объясни подробно', 'Дай только число',
                  'У 7 котов 4 лапы. Сколько всего лап? Ответь и объясни ход решения.',
                  'Сколько всего 12, 40?\nОтветь числом.', 'Что вернёт Python для len([1,2])? Только число.'):
            self.assertIsNone(parse(q),q)
