"""Disposable, opt-in trial only. Never pass a chat, file, memory or tool here."""
import hashlib,json,os
from time import perf_counter
from .config import build_id
from .router import ASSETS
from .engine import serving

def public_ids(client):
    system=(ASSETS/'system.txt').read_text()
    variants=[]
    for text in ('A','Б','9','!','\n'):
        messages=[dict(role='system',content=system),dict(role='user',content=text)]
        prompt=client.post('/apply-template',json=dict(messages=messages)).raise_for_status().json()['prompt']
        variants.append(client.post('/tokenize',json=dict(content=prompt,parse_special=True,
                             add_special=False)).raise_for_status().json()['tokens'])
    return os.path.commonprefix(variants),system

def prepare(engine,mode,waiting):
    start=perf_counter()
    proof=engine.proof
    if (mode not in ('B','C') or waiting() or engine.last_ids or not proof or not proof['confirmed']
            or proof['engine']!='b13583-3432cc9af' or engine.requested!=8192 or engine.slots.task>=0
            or engine.resources and engine.resources.load.pressure):
        return dict(state='skipped')
    cancelled=waiting if mode=='C' else lambda:False
    try:
        with serving(engine,cancelled) as c:
            slots=c.get('/slots',timeout=1).raise_for_status().json()
            if len(slots)!=1 or slots[0]['is_processing']:return dict(state='busy')
            ids,system=public_ids(c)
            if not ids or waiting():return dict(state='skipped')
            key=hashlib.sha256(json.dumps([proof,build_id(),system,engine.props.get('chat_template'),
                                            ids,engine.threads,engine.batch,0,42]).encode()).hexdigest()
            result=c.post('/completion',json=dict(prompt=ids,n_predict=0,temperature=0,seed=42,
                                                   cache_prompt=True)).raise_for_status().json()
            engine.last_ids=ids
            # This build can sample despite n_predict=0. Only count it. No content.
            sampled=result.get('tokens_predicted')
            return dict(state='sampled' if sampled else 'prepared',key=key,ids=len(ids),
                        samples=sampled,cost=perf_counter()-start)
    except InterruptedError:
        return dict(state='yielded',cost=perf_counter()-start)
