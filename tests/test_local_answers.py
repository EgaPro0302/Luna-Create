from datetime import datetime,timezone,timedelta
from unittest import TestCase
from unittest.mock import patch
from luna.capabilities import local_clock
from luna.engine import Engine


class Clock(TestCase):
    def test_local_no_network_and_midnight(self):
        now=datetime(2024,3,1,0,5,tzinfo=timezone(timedelta(hours=4)))
        for q,key in (('Сколько сейчас времени?','00:05'),('Который час? Только время.','00:05'),
                      ('Какой сегодня день? Ответь одним словом.','Пятница'),
                      ('Какой вчера был день недели?','Четверг'),('Какой день недели будет послезавтра?','Воскресенье'),
                      ('Луна, какая сегодня дата?','01.03.2024'),('Какое сегодня число? Только число.','1')):
            self.assertEqual(local_clock(q,now),key,q)
        for q in ('Какое число?','Какой вчера был день? Только время.', 'Сколько времени в Париже?', 'Какой сегодня день в Токио',
                  'Какая дата сегодня и создай файл', 'Какой сегодня день через неделю?',
                  'Сколько времени нужно на обед?', 'Сколько минут до завтра?'):
            self.assertIsNone(local_clock(q,now),q)

    def test_mode_status_is_current_and_does_not_start_model(self):
        e=Engine()
        self.addCleanup(e.close)
        e.thinking='deep'
        with patch.object(e,'start',side_effect=AssertionError('no inference')):
            out=[]
            e.answer([],'Какой режим мышления включён?',[],(1,True),out.append,lambda *_:None,lambda:False)
            self.assertIn('Глубокий',out[0])
            out.clear()
            e.answer([],'Сколько сейчас времени?',[],(1,True),out.append,lambda *_:None,lambda:False)
            self.assertRegex(out[0],r'^\d\d:\d\d$')
