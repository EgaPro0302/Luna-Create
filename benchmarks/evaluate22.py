"""Offline evaluation, separate from the case generator. Never launch applications."""
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch,Mock
import json,sys
from cases22 import APPS,cases
from desktop_p0 import Engine,setup,ask
from luna import browser,web
from luna.desktop import route
from luna.executive import interpret
from luna.preflight import prepare
from luna.screen_detail import region,visual_request
from luna.task_state import Checkpoint


def run(e,row):
    q=row['request']
    group=row['group']
    fixture=row['initial']
    chat=row['id']
    if group in ('chain','mixed','app','veto','unclear'):
        text=prepare(q)
        plan=interpret(text,[]) if text else None
        return list(plan.targets) if plan and plan.kind=='launch' else []
    if group=='window':
        action=route(q)
        return list(action) if action else None
    if group=='web':
        url=web.navigation(q)
        return list(url) if url and web.safe_url(url[0]) else None
    if group=='vision':
        return list(region(q)) if visual_request(q) else None
    if group=='file':
        return ask(e,q,chat)[0]
    if group=='follow':
        if fixture.get('dom'):
            doc=dict(state='read',tab=4,text='Header',paragraphs=['Paragraph '+str(i) for i in range(1,11)])
            with patch('luna.browser.exchange',return_value=doc):
                return browser.answer(e,q,lambda:False).splitlines()[-1]
        ask(e,fixture['prior'],chat)
        result=ask(e,q,chat)[0]
        if fixture['confirm']:
            result=ask(e,'да',chat)[0]
        return result
    if group=='recovery':
        mode=fixture['mode']
        target='desktop:app'+str(APPS.index(next(a for a in APPS if a in q)))
        launch=e.desktop.controller.launch=Mock(return_value='OK')
        settings=e.access.settings()
        if mode=='unknown':
            state=Checkpoint(e,chat,'astra')
            state.start('launch',targets=[target],root=e.tool_root)
            state.begin('launch',True,app=target)
        if mode=='denied':
            settings.setValue('preset','deny')
        req='request'+str(chat)
        if mode=='duplicate':
            from luna.storage import claim_request
            claim_request(e.folder,req)
        def progress(*args):
            if mode=='revoke':
                settings.setValue('preset','read')
        try:
            e.answer([],q,[],(chat,False),Mock(),Mock(),lambda:mode=='stop',progress,
                     request_id=req if mode=='duplicate' else None)
        except (ValueError,InterruptedError) as exc:
            if mode=='duplicate' and 'уже был принят' not in str(exc):
                raise
            if mode not in ('duplicate','stop','denied'):
                raise
        finally:
            settings.setValue('preset','custom')
        return [c.args[0] for c in launch.call_args_list]
    raise AssertionError(group)


def main():
    counts=Counter()
    split=Counter()
    entries={'app'+str(i):SimpleNamespace(names=(name,)) for i,name in enumerate(APPS)}
    with TemporaryDirectory() as temp,ExitStack() as stack:
        root=Path(temp)
        desk=root/'desk'
        desk.mkdir()
        for i in range(100,0,-1):
            (desk/f'doc{i}.txt').touch()
        e=Engine(root)
        stack.callback(e.close)
        setup(e,desk)
        stack.enter_context(patch('luna.catalog.entries',return_value=entries))
        for target in ('PySide6.QtCore.QProcess.startDetached','luna.web.download','luna.web.fetch',
                       'luna.browser.exchange','luna.vision.screen_answer','subprocess.Popen'):
            stack.enter_context(patch(target,side_effect=AssertionError(target)))
        all_rows=cases()
        with open(sys.argv[1],'w') as f:
            for row in all_rows:
                try:
                    actual=run(e,row)
                    ok=actual==row['expected']
                except (AssertionError,ValueError,InterruptedError,OSError) as exc:
                    actual=type(exc).__name__+': '+str(exc)[:65]
                    ok=False
                counts[row['group']]+=int(ok)
                split[row['split']]+=int(ok)
                print(json.dumps(dict(**row,actual=actual,passed=ok),ensure_ascii=False),file=f)
    print(dict(counts),dict(split),sum(counts.values()),len(all_rows))

if __name__=='__main__':
    main()
