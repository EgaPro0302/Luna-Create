from pathlib import Path
import tempfile, time, os
from luna.text_index import search
from random import Random
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'сводка.TXT'
    cache=Path(d)/'i.db'
    rng=Random(81)
    marks={111:'Кедровый маяк',50044:'Туманный перевал',99857:'Полярная гавань'}
    expected={}
    with p.open('w',encoding='utf-8-sig',newline='\r\n') as f:
        for i in range(100000):
            code=rng.randrange(100000,999999)
            line=f'Пункт СПЕКТР{i:06d}. Номер поставки {code}. Объект: {marks.get(i,"склад")}.'
            f.write(line+'\n')
            if i in marks:expected[i]=code
    print('bytes',p.stat().st_size)
    fail=[]
    for label in ('name','id'):
        for i,code in expected.items():
            term = marks[i] if label=='name' else f'СПЕКТР{i:06d}'
            t=time.perf_counter()
            rows,n=search(p,'Номер поставки '+term+'?',cache,lambda:False)
            found=any(str(code) in text and term in text for _,text in rows)
            print(label,i+1,term,code,found,'chunks',n,'ms',round(1000*(time.perf_counter()-t),2),'labels',[k for k,_ in rows])
            if not found: fail.append(term)
    for sz in (619,620,621,2479,2480,2481,4959,4960,4961):
        p.write_text('Я'*(sz-3)+' БУКВА премия 7165 '+'а'*12000,encoding='utf8')
        assert any('БУКВА премия 7165' in t for k,t in search(p,'БУКВА',cache,lambda:False)[0]),sz
    print('boundary tests OK')
    p.write_text('Номер заказа 1902',encoding='cp1251')
    ts=p.stat().st_mtime_ns
    assert '1902' in search(p,'заказ',cache,lambda:False)[0][0][1]
    p.write_text('Номер заказа 3751',encoding='cp1251')
    os.utime(p,ns=(ts,ts))
    assert '3751' in search(p,'заказ',cache,lambda:False)[0][0][1]
    print('same size and mtime CP1251 OK')
    assert not fail,fail
