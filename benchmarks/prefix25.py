"""Public prefix only. Fresh server per arm. No chat history."""
from luna.config import profiles
from luna.engine import Engine
from luna.context import build
from time import perf_counter as clock
import json,sys

def prefix(c):
    from luna.router import ASSETS
    system=dict(role='system',content=(ASSETS/'system.txt').read_text())
    def tokens(text):
        prompt=c.post('/apply-template',json=dict(messages=[system,dict(role='user',content=text)])).raise_for_status().json()['prompt']
        return c.post('/tokenize',json=dict(content=prompt,parse_special=True,add_special=False)).raise_for_status().json()['tokens']
    import os
    ids=os.path.commonprefix([tokens(x) for x in ('A','Б','9')])
    r=c.post('/completion',json=dict(prompt=ids,n_predict=0,cache_prompt=True)).raise_for_status().json()
    print({k:r.get(k) for k in ('tokens_predicted','tokens_evaluated','timings','stop_type')},len(r['content']),file=sys.stderr,flush=True)
    return len(ids)

if __name__=='__main__':
 for i in range(3):
  for j,arm in enumerate('ABBA'):
    model=list(profiles())[i]
    e=Engine(model=model)
    try:
        start=clock()
        e.start()
        ready=clock()
        with e.client() as c:
            n=prefix(c) if arm=='B' else 0
            before=clock()
            msgs,*_=build(c,8192,[],'Назови столицу Италии.',[],[],lambda:False)
            r=c.post('/v1/chat/completions',json=dict(model=model,messages=msgs,temperature=.25,seed=42,max_tokens=512)).raise_for_status().json()
            print(json.dumps(dict(model=i,arm=arm,ready=ready-start,prefix=n,warm=before-ready,total=clock()-before,correct='рим' in r['choices'][0]['message']['content'].lower(),**r['timings'])),flush=True)
    finally:e.close()
