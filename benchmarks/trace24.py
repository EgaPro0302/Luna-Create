"""Summarize synthetic Qt traces without prompt text or screenshots."""
import json
import sys
from pathlib import Path


def fmt(value):
    return '' if value is None else str(round(value, 3)).replace('.', ',')


def summarize(path):
    print('\n## '+path.stem+'\n')
    print('| № | Очередь | История SQL | Контекст | План | Инструмент | Согласие | Вызовы | Завершено | prompt_n | cache_n | prompt_ms | Выход | ток/с |')
    print('|'+'---|'*14)
    for line in path.read_text().splitlines():
        row=json.loads(line)
        if 'build' in row:
            continue
        def duration(key):
            spans=[end-start for tag,start,end in row.get('intervals',[]) if tag==key]
            return fmt(sum(spans)) if spans else ''
        tool=next((key for key in ('file_tool','focus','tools','web','dispatch','directory')
                   if duration(key) and (key!='web' or row.get('id') in (4,8,9,11))),None)
        if row.get('id') in (6,7,16):
            tool='directory'
        if row.get('id') in (1,2,13) or 'case' in row:
            tool=None
        calls=row['measured']
        complete=[m for m in calls if m.get('state')=='complete']
        values=[row.get('id',row.get('case')),fmt(row.get('queued')),duration('history_sql'),
                duration('history'),duration('planner'),tool+' '+duration(tool) if tool else '',
                duration('consent'),row['calls'],len(complete)]
        for m in calls or [{}]:
            n,ms=m.get('predicted_n'),m.get('predicted_ms')
            rate=1000*(n-1)/ms if n and ms else None
            extra=[fmt(m.get(field)) for field in ('prompt_n','cache_n','prompt_ms','predicted_n')]
            print('| '+' | '.join(map(str,values+extra+[fmt(rate)]))+' |')


if __name__=='__main__':
    print('# Диагностика Max и инструментов\n')
    print('Интервалы в секундах, prompt_ms в миллисекундах. Пустая ячейка означает отсутствие замера. '
          'Число завершений относится к вызовам с отметкой complete. '
          'Инструмент указан по внешнему интервалу маршрута. Вложенные интервалы пересекаются. '
          'Скорость без первого токена равна 1000 × (Выход − 1) / predicted_ms. '
          'Видимый чат пронумерован с единицы, offscreen с нуля.')
    for arg in sys.argv[1:]:
        summarize(Path(arg))
