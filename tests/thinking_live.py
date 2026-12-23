"""Check backend reasoning separation without printing or storing reasoning."""
import subprocess
import tempfile
from pathlib import Path
from time import monotonic,sleep
import httpx
from luna.qwen35 import MODEL
from luna.config import RUNTIME

MODEL.verify()
with tempfile.TemporaryDirectory() as tmp:
    socket = str(Path(tmp)/'test.sock')
    proc = subprocess.Popen([str(RUNTIME/'llama-server'),'-m',str(MODEL.path),
        '--offline','--no-webui','--host',socket,'-t','4','-c','4096','-np','1','--jinja',
        '--reasoning','on','--reasoning-format','deepseek','--reasoning-budget','128',
        '--chat-template-kwargs','{"enable_thinking":true}'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=socket),base_url='http://localhost',timeout=120) as c:
            deadline = monotonic()+90
            while True:
                assert proc.poll() is None and monotonic()<deadline
                try:
                    if c.get('/health').is_success:
                        break
                except httpx.HTTPError:
                    pass
                sleep(.2)
            choice = c.post('/v1/chat/completions',json=dict(messages=[dict(role='user',
                content='Сколько будет 25 плюс 17? Назови только число.')],max_tokens=256,temperature=0)).raise_for_status().json()['choices'][0]
            m = choice['message']
            print('separate',bool(m.get('reasoning_content')),'exact',m['content'].strip()=='42','finish',choice['finish_reason'])
            assert m.get('reasoning_content') and '<think' not in m['content']
    finally:
        proc.terminate()
        proc.wait(15)
