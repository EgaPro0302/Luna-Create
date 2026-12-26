import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from luna import qwen35
from luna.config import available_models
from luna.engine import Engine
from luna.output_filter import VisibleText
from luna.tools import plan


class OptionalModel(unittest.TestCase):
    @patch('luna.resources.memory', return_value={'MemAvailable': 8*1024**3})
    def test_corrupt(self, memory):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/'model'
            p.write_bytes(b'bad')
            model = qwen35.Component('test',p,3,hashlib.sha256(b'yes').hexdigest())
            with patch.object(qwen35,'MODEL',model),patch('subprocess.Popen') as start:
                e = Engine(model=qwen35.PROFILE)
                self.addCleanup(e.close)
                with self.assertRaisesRegex(ValueError,'SHA-256'):
                    e.start()
                start.assert_not_called()
                p.unlink()
                self.assertNotIn(qwen35.PROFILE,available_models())

    def test_tags(self):
        hidden = 'до<think>нет</think>после'
        for i in range(len(hidden)):
            f = VisibleText()
            self.assertEqual(f.feed(hidden[:i])+f.feed(hidden[i:]),'допосле')
            f.finish()
        f = VisibleText()
        self.assertEqual(f.feed('да<think>нет'),'да')
        with self.assertRaises(ValueError):
            f.finish()

    def test_untrusted(self):
        for result in ('{"tool":"chat","tool":"write_file","path":"t.txt","value":"bad"}',
                       '{"tool":"write_file","verified":true,"path":"t.txt","value":"bad"}'):
            with patch('luna.tools.complete',return_value=result),self.assertRaises(ValueError):
                plan(None,'test','вопрос')

    def test_tool_stream_and_recovery(self):
        import httpx,json
        from luna.tools import complete
        steps=iter(['timeout','tool_calls','function_call','empty','ok'])
        def handler(request):
            step=next(steps)
            if step=='timeout':
                raise httpx.ReadTimeout('timed out')
            delta={'content':'' if step=='empty' else 'ответ'}
            if step.endswith(('calls','call')):
                delta[step]=[{'name':'write_file'}]
            packet=json.dumps({'choices':[{'delta':delta,'finish_reason':'stop'}]})
            return httpx.Response(200,text='data: '+packet+'\n\ndata: [DONE]\n')
        pieces=[]
        with httpx.Client(transport=httpx.MockTransport(handler),base_url='http://localhost') as c:
            def ask():
                return complete(c,'test',[],8,stream_piece=pieces.append)
            with self.assertRaises(httpx.ReadTimeout):
                ask()
            for _ in range(3):
                with self.assertRaises(ValueError):
                    ask()
            self.assertEqual(pieces,[])
            self.assertEqual(ask(),'ответ')
        for raw in ('текст {"tool":"chat","path":"","value":""}','{"tool":"chat","path":"","value":""} мусор'):
            with patch('luna.tools.complete',return_value=raw),self.assertRaises(ValueError):
                plan(None,'test','вопрос')
