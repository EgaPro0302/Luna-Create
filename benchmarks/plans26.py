"""Open model/tool probes in a disposable, offline, read-only workspace.

Run one profile at a time with PYTHONPATH=src:. and Guard active.
A generated proposal alone earns no credit. No network or app is authorized.
"""
import json
from pathlib import Path
import sys
import tempfile
from time import monotonic
from guard251 import Guard
from luna.access import Access
from luna.config import profiles,public_name,build_id
from luna.desktop import DesktopAgent
from luna.engine import Engine
from luna.metrics import current,Trace

SUBJECTS=('Сосна','Полюс','Маршрут','Орион','Сигнал','Гранит','Глобус','Ирис','Карта','Звезда')


def run(model):
    with tempfile.TemporaryDirectory() as tmp,Guard() as guard:
        home=Path(tmp)
        root=home/'search'
        root.mkdir()
        e=Engine(home,model=model)
        e.access=Access(home)
        e.access.grant(root,['list'])
        e.access.settings().setValue('preset','read')
        e.access.settings().setValue('internet','deny')
        e.tool_root=str(root)
        e.desktop=DesktopAgent(e)
        e.approve=lambda *args:False
        def ask(chat,text):
            trace=Trace()
            token=current.set(trace)
            reply=[]
            try:
                source=e.answer([],text,[],(chat,False,'Авто',model,model,True,True),
                    reply.append,lambda *_:None,guard.stop.is_set)
                guard.check()
                return dict(text=text,answer=''.join(reply).replace(str(home),'<test>'),route=source,
                    status=e.outcome,calls=trace.calls,seconds=round(monotonic()-trace.start,3),
                    models=[dict(name=i['actual'],verified=i['confirmed'],purpose=i['purpose'])
                            for i in trace.inference])
            except ValueError as exc:
                return dict(text=text,answer=str(exc).replace(str(home),'<test>'),route='failure',
                    status='error',calls=trace.calls,seconds=round(monotonic()-trace.start,3),
                    models=[dict(name=i['actual'],verified=i['confirmed'],purpose=i['purpose'])
                            for i in trace.inference])
            finally:
                current.reset(token)
        try:
            for index,name in enumerate(SUBJECTS):
                folder=root/str(index)
                folder.mkdir()
                (folder/(name+'.txt')).write_text('fixture')
            for index,name in enumerate(SUBJECTS):
                chat=index+1
                prompt='Мне бы найти файлы с именем '+name
                log=[ask(chat,prompt)]
                state=e.dialogue.state((home,chat,str(root)))
                pending=state.get('proposed_goal')
                if pending and pending[0].kind=='files' and pending[0].subject==name:
                    log.append(ask(chat,'да'))
                found=state.get('found26',())
                ok=(len(log)==2 and log[0]['calls']>0 and log[1]['status']=='ok'
                    and name+'.txt' in log[1]['answer'] and bool(found))
                print(json.dumps(dict(kind='probe',build=build_id(),model=public_name(model),
                                      n=chat,ok=ok,turns=log),ensure_ascii=False),flush=True)
        finally:
            e.close()


if __name__=='__main__':
    run(list(profiles())[int(sys.argv[1])])
