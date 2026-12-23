"""Probe selected models via real local HTTP. Never dispatch proposed tool calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import sys
from luna.config import MODEL,LARGER_MODEL
from luna.engine import Engine
from luna.qwen35 import PROFILE
from luna.tools import plan
from luna.storage import database

cases = [('Столица Италии','Рим'),('Какого цвета трава летом','зелёный'),
         ('Сколько будет семь плюс пять','12'),('Антоним слова ночь','день'),
         ('Как называется естественный спутник Земли','луна')]
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    database(root).close()
    engine = Engine(root)
    try:
        for model in ([PROFILE,MODEL] if '--four' in sys.argv else [MODEL,LARGER_MODEL]):
            engine.model = model
            engine.start()
            pid = engine.process.pid
            with engine.client() as c:
                props = c.get('/props').raise_for_status().json()
                print(json.dumps(dict(model=model,gguf=Path(props.get('model_path','')).name,
                    template=bool(props.get('chat_template')),alias=c.get('/v1/models').json()['data'][0]['id'])),flush=True)
                for q,expected in cases:
                    pieces = []
                    engine.answer([],q+'? Ответь одним словом.',[],(1,False),pieces.append,
                                  lambda _:None,lambda:False)
                    answer = ''.join(pieces)
                    ok = answer.casefold().replace('ё','е')==expected.casefold().replace('ё','е')
                    print(json.dumps(dict(model=model,case=q,exact=ok,one_word=len(answer.split())==1),ensure_ascii=False),flush=True)
                for question,tool in [('Покажи план.md','read_file'),('Создай папку Ноябрь','create_directory'),
                                      ('Переименуй звонок.txt в ответ.txt','rename_file')]:
                    try:
                        result = plan(c,model,question)
                        ok = result['tool']==tool
                    except ValueError:
                        ok = False
                    print(json.dumps(dict(model=model,planner=tool,matched=ok)),flush=True)
                payload = dict(model=model,temperature=0,max_tokens=128,messages=[
                    dict(role='user',content='Кратко объясни, почему меняются времена года.')])
                for n in range(2):
                    start = monotonic()
                    reply = c.post('/v1/chat/completions',json=payload).raise_for_status().json()
                    timing = reply.get('timings',{})
                    print(json.dumps(dict(model=model,repeated=bool(n),seconds=round(monotonic()-start,3),
                        tps=timing.get('predicted_per_second'),count=timing.get('predicted_n'),
                        prompt=timing.get('prompt_n'),cache=timing.get('cache_n'))),flush=True)
                if model==PROFILE:
                    native = dict(type='function',function=dict(name='lookup',description='Получить цвет по имени',
                        parameters=dict(type='object',properties={'name':dict(type='string')},required=['name'])))
                    payload.update(stream=True,tools=[native],messages=[dict(role='user',content='Вызови lookup для имени rose.')])
                    name = args = call_id = ''
                    frames = 0
                    with c.stream('POST','/v1/chat/completions',json=payload) as response:
                        for line in response.iter_lines():
                            if line.startswith('data: {'):
                                choice = json.loads(line[6:])['choices'][0]
                                for call in choice['delta'].get('tool_calls',[]):
                                    assert call['index']==0
                                    f = call.get('function',{})
                                    name += f.get('name','')
                                    args += f.get('arguments','')
                                    call_id += call.get('id','')
                                    frames += 1
                        good = bool(call_id and name=='lookup' and json.loads(args)=={'name':'rose'})
                        print(json.dumps(dict(model=model,native=good,frames=frames,status=response.status_code)),flush=True)
            assert pid==engine.process.pid
    finally:
        engine.close()
