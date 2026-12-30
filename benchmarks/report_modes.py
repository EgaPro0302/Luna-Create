"""Check and combine isolated synthetic mode trials. Never run this on private logs."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean,median
import sys

from benchmarks.modes25 import IDS,QUESTIONS,strict
from luna.binding import expected


def check(valid,message):
    if not valid:
        raise ValueError(message)


def read(path):
    rows=[json.loads(s) for s in Path(path).read_text().splitlines()]
    end=rows[-1]
    check(end['kind']=='end' and not end['aborted'] and not any(r['kind']=='abort' for r in rows),
          'Guard stopped or incomplete run')
    check(len({r['build'] for r in rows})==len({r['run_id'] for r in rows})==1,'Mixed runs')
    ready,=[r for r in rows if r['kind']=='ready']
    profile,arm=ready['profile'],ready['arm']
    check(ready['model']==expected(IDS[profile])[0] and ready['ctx']==8192 and ready['threads']==4,
          'Unexpected model, context or thread count')
    native=profile=='max' and int(arm)>0
    refs={name:target for name,question,target in QUESTIONS}
    start=None
    for row in rows:
        if row['kind']=='begin':
            check(start is None,'Overlapping questions')
            start=row
        if row['kind']!='result':
            continue
        check(start is not None and start['case']==row['case'] and row['same_pid'] and row['arm']==arm and
              row['profile']==profile,'Missing question, restart or arm drift')
        check(row['exact']==strict(row['output'],refs[row['case']]),'Inconsistent grade')
        check(bool(row['reasoning_chunks'])==native,'Thinking observation differs from requested arm')
        samples=[r for r in rows if r['kind']=='load' and start['at']<=r['at']<=row['at']]
        check(not any(s['pressure'] for s in samples),'Resource pressure')
        timing=row['timings']
        check(0<(row['first'] or float('inf'))<=row['elapsed'] and row['stop'] in ('stop','length'),'No visible answer or unsupported finish')
        yield dict(profile=profile,arm=arm,build=row['build'],run=row['run_id'],case=row['case'],
                   first_s=round(row['first'],5),full_s=round(row['elapsed'],5),answer=row['output'],correct=row['exact'] and row['stop']=='stop',finish=row['stop'],
                   prompt=row['usage']['prompt_tokens'],cached=row['usage'].get('prompt_tokens_details',{}).get('cached_tokens',0),
                   predicted=timing['predicted_n'],decode_ms=timing['predicted_ms'],reasoning_chunks=row['reasoning_chunks'],
                   cpu_s=round(row['cpu_s'],3),pauses=row['pauses'],samples=len(samples),
                   cpu_percent=round(mean(s['cpu'] for s in samples),2) if samples else None,
                   peak_pss_mib=round(max(s['pss_kb'] for s in samples)/1024,1) if samples else None,
                   peak_temp_c=max(s['temp'] for s in samples) if samples else None)
        start=None
    check(start is None,'Incomplete case')


def summarize(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[r['profile'],r['arm']].append(r)
    summary=[]
    profiles={}
    for (profile,arm),data in sorted(groups.items()):
        cases={row['case'] for row in data}
        check(len(cases)==len(data),'Repeated case')
        check(cases==profiles.setdefault(profile,cases),'Unpaired data')
        wall=sum(r['full_s'] for r in data)
        cpu=sum(r['cpu_s'] for r in data)
        samples=sum(r['samples'] for r in data)
        decode=sum(r['decode_ms'] for r in data)
        summary.append(dict(profile=profile,arm=arm,n=len(data),correct=sum(r['correct'] for r in data),
           median_first_s=round(median(r['first_s'] for r in data),3),median_full_s=round(median(r['full_s'] for r in data),3),
           elapsed_s=round(wall,3),cpu_s=round(cpu,2),cores=round(cpu/wall,3),
           system_cpu_pct=round(sum((r['cpu_percent'] or 0)*r['samples'] for r in data)/samples,2) if samples else None,
           peak_pss_mib=max((r['peak_pss_mib'] or 0) for r in data),peak_temp_c=max((r['peak_temp_c'] or 0) for r in data),
           truncated=sum(r['finish']=='length' for r in data),soft_pauses=sum(r['pauses'] for r in data),observed=sum(r['reasoning_chunks']>0 for r in data),
           decode_tps=round(1000*sum(max(0,r['predicted']-1) for r in data)/decode,3) if decode else None))
    return summary


if __name__=='__main__':
    details=[r for p in sys.argv[1:] for r in read(p)]
    print(json.dumps(dict(summary=summarize(details),details=details),ensure_ascii=False,indent=2))
