"""One real engine, two installed model sizes, private temporary profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from contextlib import closing
from luna.config import MODEL,LARGER_MODEL,available_models
from luna.storage import database
from luna.engine import Engine

if LARGER_MODEL not in available_models():
    raise SystemExit('Для сравнения нужна локальная 3B')

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    with closing(database(root)) as db,db:
        db.execute("INSERT INTO chats VALUES(1,'A','')")
    engine=Engine(root,output=256)
    previous=None
    try:
        for q,expected in [('Привет',MODEL),('Сравни 2 и 3. Ответь одним словом, какое число больше.',LARGER_MODEL),
                           ('Как дела?',MODEL)]:
            times=[]
            answer=[]
            before=perf_counter()
            engine.answer([],q,[],(1,False,'Авто','Авто',MODEL,True,True),answer.append,
                          lambda n:times.append((n,perf_counter()-before)),lambda:False)
            assert engine.model==expected and answer
            assert not previous or previous.poll() is not None
            previous=engine.process
            print(engine.model,times,round(perf_counter()-before,3),''.join(answer)[:75],flush=True)
    finally:
        engine.close()
