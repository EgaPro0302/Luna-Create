"""One real model classification, clean home. All effects are intercepted."""
from pathlib import Path
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
import sys,json,time
from luna.config import profiles,public_name
from luna.engine import Engine
from luna.desktop import DesktopAgent
from luna.access import Access
from luna.metrics import current,Trace
from guard251 import Guard

def run(model):
    with TemporaryDirectory() as tmp, Guard() as thermal:
        root=Path(tmp)
        e=Engine(root,model=model)
        e.access=Access(root)
        e.desktop=DesktopAgent(e)
        e.approve=Mock(return_value=False)
        e.desktop.controller.launch=Mock(side_effect=AssertionError)
        q='Мне нужна программа Kate'
        t=time.monotonic()
        result=[]
        trace=Trace()
        token=current.set(trace)
        try:
            with patch('luna.web.open_url',side_effect=AssertionError),patch('luna.browser.exchange',side_effect=AssertionError):
                source=e.answer([],q,[],(1,False,'Авто',model,model,True,True),result.append,Mock(),thermal.stop.is_set)
            reply=''.join(result)
            print(json.dumps(dict(profile=public_name(model),query=q,reply=reply,source=source,
                                  status=e.outcome,calls=trace.calls,seconds=round(time.monotonic()-t,3),
                                  confirmed=bool(e.proof and e.proof.get('confirmed'))),ensure_ascii=False),flush=True)
            assert trace.calls>0 and 'Kate' in reply and e.outcome=='waiting'
            e.desktop.controller.launch.assert_not_called()
        finally:
            current.reset(token)
            e.close()

if __name__=='__main__':
    run(list(profiles())[int(sys.argv[1])])
