"""Recompute the release tables from synthetic JSONL. Standard library only."""
import json,sys,math
from pathlib import Path
from statistics import median
from collections import defaultdict
NAMES=['Lite','Medium','Max','Базовое зрение','Max Vision']

def rate(calls):
    valid=[c for c in calls if c.get('predicted_ms',0)>0 and c.get('predicted_n',0)>1]
    if valid and len(valid)==len(calls):
        return 1000*sum(c['predicted_n']-1 for c in valid)/sum(c['predicted_ms'] for c in valid)

def admissible(r):
    calls=r['attempts']
    if (not r['matches'] or not r['accepted'] or not calls or not r['correct']
            or any(not c.get('confirmed') or c.get('actual_id')!=c.get('selected_id') for c in calls)):
        return False
    if r['meaning'] is None or r['paint'] is None:return False
    for t,text in r['samples']:
        if t>=r['meaning']:break
        if not r['response'].startswith(text):return False
    return True

def num(x):
    return '—' if x is None else f'{x:.3f}'
def stats(values):
    a=sorted(v for v in values if v is not None)
    if not a:return '—'
    return num(median(a))+' / '+(num(a[math.ceil(.95*len(a))-1]) if len(a)>=30 else '—')+' / '+num(a[-1])

def report(folder):
    groups=defaultdict(list)
    print('# Измерения dev25.1\n')
    print('Время в секундах. Идентификаторы запусков сокращены до восьми символов. В исходных JSONL есть полные SHA и run_id. «Да» в столбце ОС требует доказательств загрузки всех весов процесса. Время неверного финала также показано.\n')
    print('| Проба | ID | Вершина | Длит. | Пик °C | PSS ГиБ | Исход |')
    print('|---|---|---|---:|---:|---:|---|')
    rows=[]
    for f in sorted(folder.glob('*.jsonl')):
        data=[json.loads(line) for line in f.open()]
        if not data:continue
        run=data[0]['run_id'][:8]
        assert all(r['run_id']==data[0]['run_id'] and r['build']==data[0]['build'] for r in data)
        load=[r for r in data if r['kind']=='load']
        if not load:continue
        peak=max(r['temp'] for r in load)
        mem=max(r['pss_kb'] for r in load)/1048576
        outcome='стоп по температуре' if any(r['kind']=='abort' for r in data) else 'завершено' if data[-1]['kind']=='end' else 'неизвестно'
        print(f"| {f.stem} | {run} | {data[0]['build'][:10]} | {num(data[-1].get('duration'))} | {peak} | {mem:.2f} | {outcome} |")
        for r in data:
            if r['kind']=='cpu':
                rows.append([run,'Max',r['arm'],'HTTP 64','—','—','—','—',num(r['elapsed']),num(rate([r])),'нет'])
            if r['kind']!='answer':continue
            calls=r['attempts']
            proof='да' if calls and all(c.get('confirmed') for c in calls) else 'нет'
            key=(r['build'][:8],NAMES[r['profile']],r['mode'],r['state'],r['requested_pause'])
            groups[key].append(r)
            rows.append([run,key[1],key[3],str(r['correct']),str(r['chars']),num(r['meaning']),num(r['paint']),
                         num(r['trace'].get('ready') if r['trace'] else None),num(r['enter']-r['boot']+r['paint'] if r['paint'] else None),num(rate(calls)),proof])
    print('\n| ID | Профиль | Этап | Эталон | Знаков | Мысль | Финал | Снова готова | От запуска¹ | ток/с | ОС |')
    print('|---|---|---|---|---:|---:|---:|---:|---:|---:|---|')
    for row in rows:print('| '+' | '.join(row)+' |')
    print('\n¹ Для HTTP показана длительность запроса. Для следующих вопросов от запуска учтены все предыдущие действия и паузы. Условный токен первого шага исключён из decode. Скорость на коротком ответе не подтверждает устойчивый темп.\n')
    print('| SHA · профиль · режим · состояние · пауза | Завершено / принято / верно | В срок / завершено | В срок / верно | Целиком ≤2 с | Без подтверждения ОС | Финал p50 / p95 / макс. | Худший ID |')
    print('|---|---|---|---|---|---|---|---|')
    for key,rs in groups.items():
        valid=[r for r in rs if admissible(r)]
        visual=rs[0]['profile']>=3
        timely=sum(r['meaning']<=(3 if visual else 1) for r in valid)
        full='—' if visual else str(sum(r['paint']<=2 for r in valid))
        verified=sum(all(c.get('confirmed') for c in r['attempts']) and bool(r['attempts']) for r in rs)
        good=sum(r['correct'] for r in rs)
        worst=max(rs,key=lambda r:r['paint'] or 0)
        print('|',' · '.join(map(str,key)),f"| {len(rs)} / {sum(r['accepted'] for r in rs)} / {good} | {timely}/{len(rs)} |",
              f"{timely}/{good}" if good else '—',f"| {full} | {len(rs)-verified} | {stats([r['paint'] for r in rs])} | {worst['run_id'][:8]} |")
    print('\nТолько QTest Wayland, обычный фон. Это сводка завершённых наблюдений. Прерванные попытки, пропуски и раздельные знаменатели приведены в отчёте релиза. Нули без доказательства ОС не означают неверный ответ. Физическая видимость не установлена.')
if __name__=='__main__':report(Path(sys.argv[1]))
