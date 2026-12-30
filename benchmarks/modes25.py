"""Synthetic controlled thinking comparison. The reasoning stream is discarded."""
import argparse, json, os
from contextlib import ExitStack
from pathlib import Path
from time import monotonic as now
from benchmarks.guard251 import Guard,log
from benchmarks.modes_guard import Cooler,recover,limits
from luna.engine import Engine,serving
from luna import binding
from luna.qwen35 import PROFILE
from luna.config import MODEL,LARGER_MODEL
from luna.output_filter import VisibleText
from luna.context import build

# Answers are fixed before inference. The model never gets a reference answer.
QUESTIONS=(
 ('capital','Как называется столица Португалии? Ответь только названием.','лиссабон'),
 ('rank','В забеге Оля обогнала спортсменку, которая шла второй. На каком месте теперь Оля? Ответь только цифрой.','2'),
 ('python','Что выведет Python? Ответь только числом.\nf = [lambda: i for i in range(5)]\nprint(f[0]() + f[2]())','8'),
 ('discount','Цену товара повысили на 20%, затем снизили на 20%. После этого он стоит 1440 рублей. Сколько стоил товар изначально? Ответь только целым числом.','1500'),
 ('order','Лена приехала позже Петра, но раньше Анны. Илья приехал раньше Анны, но позже Лены. Кто приехал третьим? Ответь только именем.','илья'),
 ('document','Извлечение из журнала. [1] Релиз X-13 согласован на 17 мая. [2] Релиз X-31 отложен до 22 мая. [3] Поправка к [1] для X-13 — перенести на 19 мая. Какое число теперь назначено для X-13? Ответь только числом.','19'),
 ('family','У Марины две сестры и три брата. Сколько сестёр у брата Марины? Ответь только числом.','3'),
 ('loop','Какое число выведет эта программа Python? Верни только число.\ns=0\nfor i in range(1,8):\n    if i%3==0: continue\n    s+=i\nprint(s)','19'),
 ('logic','Только одно из высказываний верно. Аня говорит «Ключ у Бори». Боря говорит «У меня нет ключа». Вера говорит «Ключ не у Ани». Ключ у одного из них. Кто держит ключ? Напиши только имя в именительном падеже.','аня'),
 ('work','Первая труба наполняет бак за 6 часов, а вторая за 3 часа. За сколько минут они наполнят пустой бак вместе? Дай только число.','120'),
 ('days','Позавчера был четверг. Каким днём недели будет послезавтра? Ответь одним словом в именительном падеже.','понедельник'),
 ('ledger','Отчёт. Склад А принял 16 пачек по 5 листов, склад Б принял 14 пачек по 8. Затем А передал Б 12 листов. Сколько листов стало суммарно на двух складах? Дай только число.','192'),
)
IDS={'max':PROFILE,'lite':MODEL,'medium':LARGER_MODEL}

def ticks(pid):
    parts=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    return (int(parts[11])+int(parts[12]))/os.sysconf('SC_CLK_TCK')

def strict(text,key):
    return text.strip().strip('.! **«»"\x60\n').strip().casefold()==key

def run(profile,arm,offset,n):
    limits()
    if arm not in (('0','96','192','256') if profile=='max' else ('plain','guide','format')):
        raise ValueError('Unsupported comparison arm')
    if offset<0 or offset+n>len(QUESTIONS) or not 1<=n<=6:
        raise ValueError('Choose 1–6 consecutive questions')
    with Guard() as g,ExitStack() as stack:
        e=Engine(model=IDS[profile])
        stack.callback(e.close)
        start=now()
        e.start(g.stop.is_set)
        assert e.proof['confirmed'] and e.proof['weights'][0]['sha256']==binding.expected(e.model)[0]
        pid=e.process.pid
        log(kind='ready',profile=profile,arm=arm,model=e.proof['weights'][0]['sha256'],load=now()-start,engine=e.proof['engine'],threads=e.running_threads,ctx=e.limit)
        cooler=stack.enter_context(Cooler(e.process,g))
        for i,(case,question,key) in enumerate(QUESTIONS[offset:offset+n]):
            if i:recover(g)
            log(kind='begin',case=case,arm=arm)
            start=now(); cpu=ticks(pid);paused=cooler.pauses
            with serving(e,g.stop.is_set) as c:
                native=profile=='max'
                budget=int(arm) if native else 0
                control=dict(chat_template_kwargs={'enable_thinking':bool(budget)},reasoning_format='deepseek',reasoning_budget_tokens=budget) if native else {}
                extra='' if native or arm=='plain' else '\nПроверь все условия и порядок действий. Выведи только запрошенный ответ без объяснений.'
                options={}
                if arm=='format':
                    from luna.structure import format_options
                    extra,options=format_options(question)
                msgs,*_=build(c,e.limit,[],question,[],[],g.stop.is_set,suffix=extra,template_options=control)
                payload=dict(model=e.model,messages=msgs,max_tokens=budget+96,seed=42,temperature=.25,stream=True,stream_options={'include_usage':True},**control)
                payload.update(options)
                first=None;num=0;out=[];status=None;timing={};usage={};visible=VisibleText()
                with c.stream('POST','/v1/chat/completions',json=payload) as r:
                    r.raise_for_status()
                    for line in r.iter_lines():
                        g.check()
                        if not line.startswith('data:') or line.strip()=='data: [DONE]':continue
                        packet=json.loads(line[5:])
                        if packet.get('timings'):timing=packet['timings']
                        if packet.get('usage'):usage=packet['usage']
                        for choice in packet['choices']:
                            d=choice['delta']
                            if d.get('reasoning_content') or d.get('reasoning'):num+=1
                            text=visible.feed(d.get('content') or '')
                            if text.strip() and first is None:first=now()-start
                            if text:out.append(text)
                            if choice.get('finish_reason'):status=choice['finish_reason']
                visible.finish()
                binding.check(e)
            elapsed=now()-start;work=ticks(pid)-cpu
            answer=''.join(out).strip()
            log(kind='result',case=case,arm=arm,profile=profile,budget=budget,first=first,elapsed=elapsed,
                cpu_s=work,cores=work/elapsed,pauses=cooler.pauses-paused,same_pid=e.process.pid==pid,reasoning_chunks=num,
                exact=strict(answer,key),output=answer,stop=status,usage=usage,rate=timing.get('predicted_per_second'),timings=timing)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',choices=IDS)
    parser.add_argument('arm',help='Max: 0/96/192/256, Lite or Medium: plain/guide/format')
    parser.add_argument('offset',type=int)
    parser.add_argument('n',type=int)
    run(**vars(parser.parse_args()))
