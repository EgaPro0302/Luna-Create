import os,socket,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from luna import binding
from luna.file_tools import stamp
from luna.qwen35 import PROFILE
from luna.core import Request,route

class BindingTests(unittest.TestCase):
    def test_false_max_alias(self):
        s,other=socket.socketpair()
        with s,other:
            with self.assertRaises(ValueError):binding.peer(s,os.getpid()+10)
    def test_wrong_path(self):
        e=Mock(model=PROFILE,requested=8192,running_threads=4,sock='local')
        e.process.pid=os.getpid()
        e.process.args=['server','-m','/proc/self/fd/8','-a',PROFILE,'-c','8192','-np','1','--host','local','-t','4']
        with patch.object(Path,'read_bytes',return_value='\0'.join(e.process.args).encode()):
            with self.assertRaises(ValueError):
                binding.attest(e,(),(8,),dict(model_path='false.gguf',total_slots=1))
    def test_swapped(self):
        with tempfile.TemporaryDirectory() as root:
            a=Path(root)/'a'
            a.write_bytes(b'old')
            rev=(stamp(a.stat()),)
            with binding.pinned([a],rev) as (fd,):
                a.rename(a.with_suffix('.bak'))
                a.write_bytes(b'new')
                self.assertEqual(os.read(fd,3),b'old')
            with self.assertRaises(ValueError),binding.pinned([a],rev):pass
    def test_missing_manual(self):
        with patch('luna.core.available_models',return_value=['lite']):
            with self.assertRaises(ValueError):route(Request('Анализ',()),PROFILE,'lite')
