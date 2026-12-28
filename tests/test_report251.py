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

    def test_measurement_requires_complete_visible_answer(self):
        for change in (dict(observed=False),dict(samples=[]),dict(meaning=.7),dict(expected='рим'),
                       dict(trace={'frames':[{'sampled':5,'submitted':8.01}]}),
                       dict(samples=[(.8,'Ве'),(.9,'Вен')]),dict(wayland='offscreen'),
                       dict(samples=[(.6,'Вен'),(.7,'Ве'),(.9,'Вена')]),
                       dict(samples=[(.9,'Вена'),(.95,'Другой ответ')]),
                       dict(status='timeout'),dict(meaning=float('nan'))):
            self.assertFalse(admissible({**self.row, **change}), change)

    def test_prior_bubble_is_distinct_from_stale_prefix(self):
        from benchmarks.report251 import stream,visible_rates
        earlier=[(.1,'М')]
        row={**self.row,'prior_samples':earlier,'samples':[ *self.row['samples'], (1.1,'Вена Luna Lite · 1s')]}
        self.assertTrue(admissible(row))
        changes,problem=stream(row)
        self.assertFalse(problem)
        speed,pause=visible_rates(changes)
        self.assertAlmostEqual(speed,4/.9)
        self.assertAlmostEqual(pause,.2)
        row['samples']=earlier+row['samples']
        self.assertFalse(admissible(row))
        self.assertEqual(visible_rates(stream(row)[0]),(None,None))

    def test_attempt_binding(self):
        call=self.row['attempts'][0]
        self.assertFalse(admissible({**self.row,'trace':{'epoch':3},'attempts':[{**call,'epoch':2}]}))
        self.assertFalse(admissible({**self.row,'attempts':[{**call,'server':{'alias':'y'}}]}))
        self.assertFalse(admissible({**self.row,'attempts':[{**call,'confirmed':False}]}))

    def test_missing_and_timeout(self):
        from benchmarks.report251 import attempts,status,reason
        submit=dict(kind='submit',enter=1,at=1.1,profile=0,state='ready',mode='A')
        reply=dict(self.row,kind='answer',enter=1,at=2)
        data=[submit,reply,dict(submit,enter=4,at=4.1),dict(kind='timeout',at=5)]
        finished,missing=list(attempts(data))
        self.assertTrue(admissible(finished))
        self.assertFalse(admissible(missing))
        self.assertEqual(status(missing),'timeout')
        self.assertIn('нет финала',reason(missing))
        self.assertEqual(status(next(attempts([submit]))),'unknown')

    def test_report_grouping(self):
        from benchmarks.report251 import report
        from io import StringIO
        from contextlib import redirect_stdout
        import json,tempfile
        from pathlib import Path
        base=dict(run_id='abcdef12345',build='1234567890',profile=1,state='ready',mode='short',requested_pause=0)
        data=[dict(base,kind='submit',enter=1,at=1,load='ordinary'),
              dict(base,**self.row,kind='answer',enter=1,at=2,load='ordinary'),
              dict(base,kind='submit',enter=3,at=3,load='ordinary'),
              dict(base,kind='submit',enter=5,at=5,load='pressure')]
        out=StringIO()
        with tempfile.TemporaryDirectory() as root, redirect_stdout(out):
            (Path(root)/'sample.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in data))
            report(Path(root))
        self.assertIn('обычная | 2 | 1 | 1 | 1/2',out.getvalue())
        self.assertIn('повышенная | 1 | 0 | 0 | 0/1',out.getvalue())
        self.assertIn('abcdef12',out.getvalue())

    def test_attachment_requires_its_own_expression_and_confirmation(self):
        from benchmarks.report251 import correct
        r=dict(correct=True,profile=4,state='image0',response='31+7 = 38',expected='38',
               synthetic_transcription=['31 + 7 ='],route='attachment_ocr_vlm_arithmetic',
               attempts=[dict(purpose='vision',end=1.1)],paint=1.4,
               trace=dict(intervals=[('local_arithmetic',1.2,1.3)]))
        self.assertTrue(correct(r))
        self.assertTrue(correct({**r,'synthetic_transcription':['31 + 7 = 38']}))
        for change in (dict(response='32+7 = 38'),dict(synthetic_transcription=['32+7=39']),
                       dict(trace={}),dict(state='image1'),dict(route='adapter'),dict(paint=1.25),
                       dict(synthetic_transcription=['3 1+7']),dict(attempts=[]),dict(synthetic_transcription=[])):
            self.assertFalse(correct({**r,**change}),change)
