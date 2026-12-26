"""Offline, classification only. Never execute predicted actions."""
from collections import Counter
import json,sys,time
from pathlib import Path
from luna.desktop import route
from luna.vision import screen_intent

rows=[line.split('\t') for line in Path(__file__).with_name('routes_v1.tsv').read_text().splitlines()]
train=[(label,q) for split,label,q in rows if split=='train']
test=[(label,q) for split,label,q in rows if split=='test']
labels=sorted(set(label for label,_ in train))

def report(name,answers):
    assert len(answers)==len(test)
    matrix=Counter((label,result) for (label,_),result in zip(test,answers))
    def ratio(a,b):
        return round(a/b,3) if b else None
    metrics={}
    for label in labels:
        tp=matrix[label,label]
        metrics[label]=[ratio(tp,answers.count(label)),ratio(tp,sum(1 for l,_ in test if l==label))]
    print(json.dumps(dict(method=name,total=len(test),correct=sum(matrix[l,l] for l in labels),
                     precision_recall=metrics,matrix={l:dict((k,matrix[l,k]) for k in labels) for l in labels},
                     negative_actions=sum(matrix['none',l] for l in ('launch','remote')),
                     errors=[i+1 for i,((l,_),a) in enumerate(zip(test,answers)) if a!=l])),flush=True)

def rules(q):
    action=route(q)
    if action:
        return action[0]
    return 'vision' if screen_intent(q) else 'none'

report('rules',[rules(q) for _,q in test])
if '--models' in sys.argv:
    import numpy as np
    from luna.semantic import encode
    vectors=encode([q.lower() for _,q in train+test],lambda:False)
    def predict(scores,threshold,margin):
        best=sorted([(max(s for s,(l,_) in zip(scores,train) if l==label),label) for label in labels],reverse=True)
        return best[0][1] if best[0][0]>=threshold and best[0][0]-best[1][0]>=margin else 'none'
    n=len(train)
    sim=vectors@vectors[:n].T
    np.fill_diagonal(sim[:n],-1)
    _,threshold,margin=max((sum(predict(s,t,m)==label for s,(label,_) in zip(sim,train)),t,m)
                            for t in (.4,.55,.7,.8) for m in (.01,.05,.1))
    print('RuBERT leave-one-out',threshold,margin,flush=True)
    report('RuBERT',[predict(s,threshold,margin) for s in sim[n:]])
    from luna.engine import Engine
    from luna.tools import complete
    e=Engine(limit=4096)
    try:
        e.start()
        answers=[]
        system='Выбери один маршрут. Запрет, цитата, условие, вопрос о действии или неясность означают none.\n'+'\n'.join(q+' → '+l for l,q in train)
        with e.client() as client:
            for _,q in test:
                text=complete(client,e.model,[dict(role='system',content=system),dict(role='user',content=q)],20,
                    response_format={'type':'json_schema','json_schema':{'name':'route','schema':{'type':'string','enum':labels}}})
                result=json.loads(text)
                assert result in labels
                answers.append(result)
        report('Qwen Lite',answers)
    finally:
        e.close()
