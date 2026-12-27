"""One real model process. Compare C++ subprocess with persistent Python client."""
import json,subprocess,sys,time,statistics
from luna.engine import Engine
e=Engine(limit=4096)
try:
    e.start()
    results={'python':[],'cpp':[]}
    with e.client() as c:
        for i in range(5):
            body=json.dumps(dict(prompt='Опиши принцип работы очереди сообщений.',n_predict=32,
                                 ignore_eos=True,temperature=0,seed=13,cache_prompt=True,stream=False))
            responses=[]
            for name in list(results)[::1 if i%2 else -1]:
                start=time.monotonic()
                if name=='python':
                    reply=c.post('/completion',content=body,headers={'Content-Type':'application/json'}).raise_for_status().json()
                else:
                    reply=json.loads(subprocess.check_output([sys.argv[1],e.sock],input=body.encode(),timeout=45))
                elapsed=time.monotonic()-start
                assert reply['timings']['predicted_n']==32
                responses.append(reply['content'])
                if i:results[name].append(round(1000*elapsed,2))
            assert responses[0]==responses[1]
    for name,samples in results.items():
        print(name,samples,statistics.median(samples))
finally:
    e.close()
