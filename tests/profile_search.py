"""Small fixed Russian retrieval set, identical candidate pool for both paths."""
from pathlib import Path
import tempfile
from time import perf_counter
from statistics import median
from luna.documents import ranked

cases=[
    ('Поезд прибывает на станцию в 05:14','Во сколько человек окажется на вокзале?'),
    ('Дежурный педиатр принимает детей до вечера','К кому записать заболевшего ребёнка?'),
    ('Велосипеды выдаются напрокат у главных ворот','Где арендовать двухколёсный транспорт?'),
    ('Старые аккумуляторы сдавайте в пункт утилизации','Куда отнести ненужные батарейки?'),
    ('Погашение задолженности выполняется до пятницы','Когда вернуть долг?'),
    ('Вход в музей бесплатный для школьников','Сколько стоит билет ученику?'),
    ('Поставщик обязан заменить бракованную продукцию','Кто обменяет дефектный товар?'),
    ('Аренда офиса оплачивается раз в месяц','Как часто платить за помещение?'),
]
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'cases.md'
    path.write_text('\n'.join(row[0] for row in cases))
    for mode,cache in [('lexical',None),('hybrid',Path(tmp)/'cache')]:
        timings=[]
        ranks=[]
        for expected,q in cases:
            t=perf_counter()
            rows,_=ranked(path,q,cache)
            timings.append(round((perf_counter()-t)*1000,2))
            ranks.append(next((i for i,(_,text) in enumerate(rows,1) if expected==text),0))
        print(mode,ranks,'top1',ranks.count(1),'top3',sum(0<i<=3 for i in ranks),
              'first ms',timings[0],'warm median ms',median(timings[1:]))
