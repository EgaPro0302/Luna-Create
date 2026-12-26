from luna.engine import Engine
from luna.context import build
from time import perf_counter
e=Engine(limit=4096)
try:
 e.start()
 with e.client() as c:
  for n in (0,25):
   history=[(r,'пример текста для проверки контекста '*14,'') for _ in range(n) for r in ('user','assistant')]
   t=[]
   for i in range(20):
    start=perf_counter()
    m,u,_=build(c,4096,history,'Как дела?',[],[],lambda:False)
    t.append(round(1000*(perf_counter()-start),2))
   print(n,len(m),u,sorted(t)[9],sorted(t)[18],flush=True)
finally:e.close()
