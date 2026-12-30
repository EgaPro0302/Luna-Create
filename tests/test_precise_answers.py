from unittest import TestCase
from luna.arithmetic import answer
from luna.structure import format_options


class Quantities(TestCase):
    def test_durations(self):
        for start in (0,45,356,635,1300,1439):
            for duration in (1,28,60,121,700,1439):
                def hhmm(minutes):
                    h,m=divmod(minutes%1440,60)
                    return f'{h:02}:{m:02}'
                q=f'Сколько минут пройдёт с {hhmm(start)} до {hhmm(start+duration)}? Ответь числом.'
                self.assertEqual(answer(q),str(duration))
        self.assertEqual(answer('Сколько минут между 9:32 и 13:00?'),'Разница в минутах — 208.')
        self.assertIn('сутках',answer('Сколько минут с 12:00 до 12:00?'))
        self.assertIsNone(answer('Сколько минут с 26:00 до 12:00?'))

    def test_exact_percent_and_comparison(self):
        for rate in range(0,121,3):
            self.assertEqual(answer(f'Сколько будет {rate}% от 2400? Только число.'),str(rate*24))
        self.assertEqual(answer('Вычисли 33,3 процента от 0,1.'),'33,3% от 0,1 = 0,0333')
        self.assertEqual(answer('0.01 % от 0.01, только ответ'),'0,000001')
        self.assertEqual(answer('Что больше: 9,11 или 9,9?'),'9,9 > 9,11')
        self.assertEqual(answer('Какое число меньше, -5.71 или -5.8? Только число.'),'-5.8')
        self.assertEqual(answer('Что меньше: 0,10 или 0.1?'),'Числа равны.')
        self.assertEqual(answer('Сколько будет .5+.25? Ответь только числом.'),'3/4')
        self.assertEqual(answer('12 + 8? Только число.'),'20')

    def test_no_action_or_mixed_questions(self):
        for q in ('Открой 20% от 30.txt','Сколько минут с 5:35 до 6:40 и поставь таймер',
                  'Сколько будет 15% от зарплаты?', '5% от 12, не считай',
                  'Что больше: 4 или 8? Объясни ход рассуждений', 'Выполни a.exec()'):
            self.assertIsNone(answer(q))

    def test_style_and_unknown_personal_inputs(self):
        for q in ('Что вернёт len([1,2])? Ответь только числом.',
                  'В очереди Ира перед Юрой. Кто первый? Ответь только именем.'):
            self.assertIn('grammar',format_options(q,compact=True)[1])
        for q in ('Как зовут мою маму? Только имя.', 'Сколько мне лет? Ответь числом.',
                  'Год моего рождения? Ответь только числом.', 'Что такое число?',
                  'Чему равна сумма 5 и 6? Не отвечай только числом.'):
            self.assertNotIn('grammar',format_options(q,compact=True)[1])

    def test_explicit_closed_forms_across_profiles(self):
        for question in (
            'У Юры две книги, у Лены три. Сколько книг всего? Дай только число.',
            'Она обошла второго бегуна. На каком месте она теперь? Ответь только цифрой.',
            'Катя младше Иры. Кто старше? Напиши только имя в именительном падеже.',
            'Какая разница между 70 и 12? Ответь только целым числом.',
            'Что выведет Python? print(5+1). Только число.',
        ):
            for compact in (False,True):
                self.assertIn('grammar',format_options(question,compact=compact)[1],question)
        for question in ('У меня два брата и три двоюродных брата. Как зовут старшего? Только имя.',
                         'Какой пароль? Только цифрой.', 'Сколько сейчас времени? Ответь числом.',
                         'Кто мой учитель? Одним словом.', 'Значения 10 и 7. Не отвечай только числом.',
                         'Реши пример 5 и 4. Только число. Потом поясни решение.',
                         'Какое число я загадал? Только число.'):
            self.assertNotIn('grammar',format_options(question)[1],question)
