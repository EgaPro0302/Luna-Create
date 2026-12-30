import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from contextlib import nullcontext
import httpx
from luna.prefix_lab import prepare
from luna.qwen35 import PROFILE
from luna.config import MODEL
from luna.resources import Load,GIB


class PublicPrefix(unittest.TestCase):
    def setUp(self):
        self.engine = SimpleNamespace(
            last_ids=(),slots=SimpleNamespace(task=-1),
            resources=SimpleNamespace(load=Load(cpu_temp=54,cpu=5,available=8*GIB)),
            requested=8192,model=PROFILE,threads=4,batch=None,
            proof=dict(confirmed=True,engine='b13583-3432cc9af',alias=PROFILE,thinking_off=True),
            props={'chat_template':'template'})
        self.client=Mock()
        self.client.get.return_value.raise_for_status.return_value.json.return_value=[{'is_processing':False}]
        self.result={'content':'','stop_type':'eos','tokens_predicted':1}
        self.client.post.return_value.raise_for_status.return_value.json.return_value=self.result
        self.server=self.enterContext(patch('luna.prefix_lab.serving',return_value=nullcontext(self.client)))
        self.enterContext(patch('luna.prefix_lab.public_ids',return_value=([2,4,6],'public system')))

    def run_idle(self,waiting=lambda:False):
        return prepare(self.engine,'idle',waiting)['state']

    def test_pure_prefix_once(self):
        self.assertEqual(self.run_idle(),'prepared')
        self.assertEqual(self.engine.last_ids,[2,4,6])
        self.client.post.assert_called_once_with('/completion',json={
            'prompt':[2,4,6],'n_predict':1,'temperature':0,'seed':42,'cache_prompt':True,'grammar':'root ::= ""'})
        self.assertEqual(self.run_idle(),'skipped')

    def test_skip_busy_hot_low_memory_wrong_model_or_waiter(self):
        self.assertEqual(self.run_idle(lambda:True),'skipped')
        for load in (Load(cpu_temp=75,available=8*GIB), Load(cpu_temp=50,available=2*GIB),
                     Load(cpu_temp=50,cpu=90,available=8*GIB),Load(available=8*GIB)):
            self.engine.resources.load=load
            self.assertEqual(self.run_idle(),'skipped')
        self.engine.resources.load=Load(cpu_temp=50,cpu=5,available=8*GIB)
        self.engine.slots.task=2
        self.assertEqual(self.run_idle(),'skipped')
        self.engine.slots.task=-1
        self.engine.model=MODEL
        self.assertEqual(self.run_idle(),'skipped')
        self.server.assert_not_called()

    def test_interrupt_or_no_eos_does_not_confirm_preparation(self):
        self.assertEqual(self.run_idle(Mock(side_effect=[False,False,True])),'yielded')
        self.assertFalse(self.engine.last_ids)
        self.result['content']='something unwanted'
        self.assertEqual(self.run_idle(),'unused')
        self.assertFalse(self.engine.last_ids)
        self.client.post.side_effect=httpx.ConnectError('socket')
        self.assertEqual(self.run_idle(),'unavailable')
        self.assertFalse(self.engine.last_ids)

if __name__=='__main__':unittest.main()
