"""Offline advisory classification. No actions, catalog changes or training."""
from pathlib import Path
from statistics import median
import time, json
from luna.executive import interpret
from luna.semantic import encode
from luna.engine import Engine

cases=[s.split('\t') for s in Path('tests/acceptance/intent-v1.tsv').read_text().splitlines()]
train={'none':['Объясни что такое браузер','не открывай код','как открыть приложение','Покажи файлы'],
       'code':['открой VS Code','запусти вскод','редактор Visual Studio Code открой'],
       'firefox':['Открой Firefox','запусти браузер фаерфокс','Открой Fire Fox']}
labels=[k for k,v in train.items() for _ in v]
vectors=encode(sum(train.values(),[]),lambda:False)
def classify(q):
    scores=vectors@encode([q],lambda:False)[0]
    best=sorted(((max(s for s,l in zip(scores,labels) if l==k),k) for k in train),reverse=True)
    return best[0][1] if best[0][0]>.75 and best[0][0]-best[1][0]>.06 else 'none'

def rules(q):
    p=interpret(q,[])
    return p.targets[0] if p and p.targets in [('code',),('firefox',)] else 'none'

def lite(q):
    prompt='Выбери одно слово. Явная команда запуска Firefox — firefox, VS Code — code. Условие, вопрос о способе, цитата, запрет и всё другое — none.'
    body=dict(messages=[dict(role='system',content=prompt),dict(role='user',content=q)],
              model=e.model,max_tokens=5,temperature=0,seed=13)
    text=c.post('/v1/chat/completions',json=body).raise_for_status().json()['choices'][0]['message']['content'].strip().lower()
    return text if text in train else 'none'

def run(fn):
    matrix={k:dict.fromkeys(train,0) for k in train}
    times=[]
    errors=[]
    for i,(expected,q) in enumerate(cases,1):
        start=time.monotonic()
        result=fn(q)
        matrix[expected][result]+=1
        if result!=expected:errors.append(i)
        times.append(round((time.monotonic()-start)*1000,2))
    print(fn.__name__,json.dumps(dict(matrix=matrix,errors=errors,p50=median(times),p95=sorted(times)[28])),flush=True)
run(rules)
run(classify)
e=Engine(limit=4096)
try:
    e.start()
    with e.client() as c:run(lite)
finally:
    e.close()
