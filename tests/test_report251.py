from unittest import TestCase
from benchmarks.report251 import admissible,rate,stats

class Score(TestCase):
    def setUp(self):
        self.row=dict(matches=True,accepted=True,attempts=[dict(confirmed=True,selected_id='x',actual_id='x')],
                      meaning=.9,paint=.96,correct=True,response='Вена',samples=[(.7,'Ве'),(.9,'Вена')])
    def test_controls(self):
        self.assertTrue(admissible(self.row))
        for change in (dict(matches=False),dict(meaning=None),dict(paint=None),dict(correct=False),
                       dict(samples=[(.2,'…'),(.9,'Вена')]),dict(samples=[(.3,'Рим'),(.9,'Вена')]),
                       dict(attempts=[dict(confirmed=True,selected_id='x',actual_id='y')])):
            self.assertFalse(admissible({**self.row,**change}),change)
    def test_pooled(self):
        self.assertEqual(rate([dict(predicted_n=2,predicted_ms=50),dict(predicted_n=3,predicted_ms=250)]),10)
        self.assertIn('—',stats(range(29)))
        self.assertNotIn('—',stats(range(30)))
