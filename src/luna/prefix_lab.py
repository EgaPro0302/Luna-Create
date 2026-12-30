"""Prepare only the public Max prefix. No chat, file, tool or memory is accepted.
Modes B/C are retained for reproducing the older experimental measurements.
"""
import hashlib,json,os
import httpx
from .qwen35 import PROFILE
from time import perf_counter
from .config import build_id
from .context import system_prompt
from .engine import serving

def public_ids(client):
    system=system_prompt(client)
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
    if (mode not in ('B','C','idle') or waiting() or engine.last_ids or not proof or not proof['confirmed']
            or proof['engine']!='b13583-3432cc9af' or engine.requested!=8192 or engine.slots.task>=0
            or engine.resources and engine.resources.load.pressure):
        return dict(state='skipped')
    if mode=='idle':
        if engine.model!=PROFILE or proof['alias']!=PROFILE or not proof.get('thinking_default_off',proof.get('thinking_off')):
            return dict(state='skipped')
        if engine.resources:
            load=engine.resources.load
            if (load.cpu_temp is None or load.cpu_temp>=70 or (load.cpu or 0)>=70 or
                    load.available is None or load.available<4*1024**3):
                return dict(state='skipped')
    cancelled=waiting if mode in ('C','idle') else lambda:False
    try:
        with serving(engine,cancelled) as c:
            slots=c.get('/slots',timeout=1).raise_for_status().json()
            if len(slots)!=1 or slots[0]['is_processing']:return dict(state='busy')
            ids,system=public_ids(c)
            if not ids or waiting():return dict(state='skipped')
            key=hashlib.sha256(json.dumps([proof,build_id(),system,engine.props.get('chat_template'),
                                            ids,engine.threads,engine.batch,0,42]).encode()).hexdigest()
            params=dict(prompt=ids,n_predict=0,temperature=0,seed=42,cache_prompt=True)
            # This build samples even with zero n_predict. The empty grammar
            # constrains production warm-up to EOS; there is no draft reply.
            if mode=='idle':
                params.update(n_predict=1,grammar='root ::= ""')
            result=c.post('/completion',json=params).raise_for_status().json()
            if cancelled():
                raise InterruptedError
            if mode=='idle' and (result.get('content') or result.get('stop_type')!='eos'):
                return dict(state='unused',cost=perf_counter()-start)
            engine.last_ids=ids
            sampled=result.get('tokens_predicted')
            return dict(state='sampled' if sampled and mode!='idle' else 'prepared',key=key,ids=len(ids),
                        samples=sampled,cost=perf_counter()-start)
    except InterruptedError:
        return dict(state='yielded',cost=perf_counter()-start)
    except (httpx.HTTPError,ValueError,KeyError,TypeError,OSError):
        # A missing cache is recoverable. Regular requests still verify the
        # model, its process and socket before sending any input.
        if mode!='idle':
            raise
        return dict(state='unavailable',cost=perf_counter()-start)
