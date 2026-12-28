"""Generate aggregate Markdown only from completed test blocks."""
from pathlib import Path
import json,sys,statistics,math
root=Path(sys.argv[1])
def median(values):
    seq=[x for x in values if x!=None]
    return f'{statistics.median(seq):.3f}' if seq else '—'
def p95(seq):
    return f'{sorted(seq)[math.ceil(.95*len(seq))-1]:.3f}' if len(seq)>=30 else '—'
def load(name,i,v):
    rows=[json.loads(line) for path in (root/name).glob(f'{i}-*-{v}.jsonl') for line in path.read_text().splitlines()]
    assert len({(r['id'],r.get('task')) for r in rows})==len(rows)
    return rows
def speeds(rows):
    for r in rows:
        for m in r.get('measured',r.get('attempts',[])):
            if m.get('predicted_ms') and m.get('predicted_n',0)>1:
                yield 1000*(m['predicted_n']-1)/m['predicted_ms']
print('''# Парная серия Wayland

Все времена в секундах. Сначала простые вопросы, затем логика. На каждую строку запланировано 30 опытов. Срок для первой мысли составляет 1 и 3 секунды соответственно. Полный ответ за 2 секунды оценивается только для простых вопросов. Успех требует точного совпадения с эталоном. Первая мысль и законченная фраза здесь совпадают, так как запрошено одно слово. Времена первой мысли по подтверждённым, завершения по всем завершённым. Неясно означает правильный итог без подтверждения момента появления в видимой области.

| Профиль | dev | Группа | Завершено | Верно | Неясно | В срок / 30 | Целиком ≤2 / 30 | Мысль p50 | Конец p50 | p95 | Макс. | ток/с | знаков/с | знаков | токенов |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|''')
for i,name in enumerate(('Lite','Medium','Max')):
    for k in (0,1):
        for v in (24,25):
            rows=[r for r in load('pairs',i,v) if r['task']==k]
            if not rows:continue
            correct=sum(r['correct'] for r in rows)
            facts=[r['fact'] for r in rows if r['fact']!=None]
            ends=[max(r['paint'] or 0,r['end']) for r in rows]
            vals=[name,v,['просто','логика'][k],len(rows),correct,correct-len(facts),sum(t<=[1,3][k] for t in facts),
                sum(bool(r['fact'] and max(t,r['fact'])<=2) for r,t in zip(rows,ends)) if not k else '—',
                median(facts),median(ends),p95(ends),round(max(ends),3),median(speeds(rows)),median(r['length']/t for r,t in zip(rows,ends)),median(r['length'] for r in rows),median(m.get('predicted_n') for r in rows for m in r['measured'])]
            print('| '+' | '.join(map(str,vals))+' |')
print('''

## Фото с примером

Время до финальной отрисовки. Считаются только примеры с подтверждённым вызовом зрения. Пропущено 30 минус число завершённых. Вызов модели сам по себе не подтверждает решение.

| Профиль | dev | Завершено | С моделью | Верно и видно | ≤3 / 30 | p50 | p95 | Макс. | ток/с |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|''')
for i,name in enumerate(('Vision','Max Vision')):
    for v in (24,25):
        rows=load('vision',i,v)
        used=[r for r in rows if r['attempts']]
        good=[r for r in used if r['visible'] and r['paint']]
        times=[r['paint'] for r in used if r['paint']]
        print('| '+' | '.join(map(str,[name,v,len(rows),len(used),len(good),sum(r['paint']<=3 for r in good),median(times),p95(times),round(max(times),3) if times else '—',median(speeds(used))]))+' |')
