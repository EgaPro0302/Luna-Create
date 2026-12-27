from unittest import TestCase
from luna.config import MODEL
from luna.metrics import Trace,caption


class Metrics(TestCase):
    def test_multiple_calls(self):
        trace = Trace()
        for n,ms in [(11,500),(51,1000)]:
            trace.record(MODEL,dict(timings=dict(predicted_n=n,predicted_ms=ms)))
        data = trace.finish('ok')
        self.assertEqual(data['rate'],40)
        data['total'] = 64.5
        self.assertEqual(caption(data),'Luna Lite · 1m 04s · 40.0 tok/s')
        self.assertIsNone(trace.finish('cancelled')['rate'])
        trace.record(MODEL,{})
        self.assertNotIn('tok/s',caption(trace.finish('ok')))

    def test_no_generation(self):
        self.assertNotIn('tok/s',caption(Trace().finish('ok')))

    def test_intervals(self):
        from luna.metrics import current,span
        trace=Trace()
        token=current.set(trace)
        try:
            with span('history'):
                with span('tokenization'):
                    pass
            trace.record(MODEL,dict(timings=dict(prompt_ms=125,predicted_n=2,predicted_ms=50)))
            data=trace.finish('ok')
            self.assertEqual(data['prefill'],.125)
            self.assertIsNone(data['first_http'])
            self.assertEqual(len(data['intervals']),2)
            self.assertGreaterEqual(data['intervals'][1][2],data['intervals'][0][2])
            self.assertNotIn('text',data)
        finally:
            current.reset(token)
