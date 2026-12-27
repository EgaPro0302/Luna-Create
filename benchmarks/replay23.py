"""From either checkout, PYTHONPATH=src:. .venv/bin/python /path/replay23.py [manifest.jsonl].
Run only in disposable profiles. JSONL keys: id, turns, effects, outcomes,
optional receipt, content, cancel, revoke, replace, missing. No model or real desktop effects.
"""
from contextlib import ExitStack
import json,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import Engine,setup,ask


def run(case):
    effects=[]
    outcomes=[]
    with TemporaryDirectory() as tmp,ExitStack() as stack:
        root=Path(tmp)
        desk=root/'Desktop'
        desk.mkdir()
        for i in range(1,41):
            (desk/f'item{i}.txt').touch()
        book=desk/'Книга 1.txt'
        # Keep the canonical ordinal fixture independent of the writing fixture.
        if case.get('content'):
            book.touch()
            (desk/'1.txt').write_text('control')
        e=Engine(root)
        stack.callback(e.close)
        setup(e,desk)
        e.access.grant(desk)
        e.desktop.controller.launch=Mock(side_effect=lambda target,*a:effects.append(target) or 'OK')
        def deliver(program,args):
            effects.append(Path(program).name+':'+Path(args[-1]).name)
            return True,1
        stack.enter_context(patch('PySide6.QtCore.QProcess.startDetached',side_effect=deliver))
        stack.enter_context(patch('luna.applications.installed',side_effect=lambda n:n!=case.get('missing')))
        stack.enter_context(patch('luna.catalog.entries',return_value={}))
        for symbol in ('luna.browser.exchange','luna.web.download','subprocess.Popen','socket.create_connection','luna.vision.screen_answer'):
            stack.enter_context(patch(symbol,side_effect=AssertionError))
        history=[]
        result=''
        for i,turn in enumerate(case['turns']):
            if i==case.get('revoke'):e.access.revoke()
            if i==case.get('replace'):
                f=desk/'item7.txt'
                f.unlink()
                f.touch()
            try:
                result,source=ask(e,turn,history=history,cancel=lambda:i==case.get('cancel'))
                history.extend([('user',turn,''),('assistant',result,source)])
                outcomes.append(e.outcome)
            except InterruptedError:
                outcomes.append('cancelled')
            except (AssertionError,ValueError,OSError) as exc:
                outcomes.append(type(exc).__name__)
        receipt=e.receipts.get((root,1,str(desk)))
        selected=receipt.path if receipt else None
        same=not case.get('receipt') or case['receipt']==selected
        disk=not case.get('content') or (case['content'] in result and result==book.read_text()
                and (desk/'1.txt').read_text()=='control' and not (desk/'main.go').exists())
        expected=case['effects']
        wrong=any(v not in expected or effects.count(v)>expected.count(v) for v in effects)
        false=any(s=='ok' and j>=case.get('effect_turn',len(outcomes)-1) and not effects
                  for j,s in enumerate(outcomes)) and (bool(expected) or case.get('open_intent',False))
        passed=effects==expected and same and disk and outcomes==case['outcomes']
        return dict(id=case['id'],passed=passed,effects=effects,outcomes=outcomes,selected=selected,
                    false_success=false,wrong=wrong,partial='partial' in outcomes,
                    extra=max(0,outcomes.count('waiting')-case['outcomes'].count('waiting')))


if __name__=='__main__':
    manifest=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name('public23.jsonl')
    for line in manifest.read_text().splitlines():
        print(json.dumps(run(json.loads(line)),ensure_ascii=False),flush=True)
