"""Frozen synthetic checks. An adapter call is never a live task success."""
import json
from pathlib import Path
from benchmarks.tasks24 import CONTROL

root=Path(__file__).resolve().parents[1]/'docs/release/dev24'
for label in ('before','after'):
    rows=[json.loads(line) for line in (root/(label+'.jsonl')).read_text().splitlines()][-len(CONTROL):]
    failures=[]
    for i,((_,expected),row) in enumerate(zip(CONTROL,rows,strict=True),1):
        assert row['id']==i
        ok=(row['effects']==[expected] if expected in ('kate','chromium') else
            not row['effects'] and (expected in (row['source'],row['status'],row['result']) or expected in row['result']))
        if not ok:
            failures.append(i)
    print(label,len(rows)-len(failures),'/',len(rows),'unmet:',failures)
