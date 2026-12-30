"""Recompute the release tables from synthetic JSONL. Standard library only."""
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

NAMES = ['Lite', 'Medium', 'Max', 'Базовое зрение', 'Max Vision']
LOAD = {'ordinary': 'обычная', 'pressure': 'повышенная', 'unknown': 'неизвестна'}
OUTCOME = {'ok': '', 'error': 'ошибка', 'cancelled': 'отмена', 'timeout': 'тайм-аут',
           'unknown': 'исход неизвестен'}


def elapsed(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


def num(x):
    return f'{x:.3f}' if elapsed(x) else '—'


def rate(calls):
    if calls and all(elapsed(c.get('predicted_ms')) and c['predicted_ms'] > 0
                     and type(c.get('predicted_n')) is int and c['predicted_n'] > 1 for c in calls):
        return 1000 * sum(c['predicted_n'] - 1 for c in calls) / sum(c['predicted_ms'] for c in calls)


def stats(values):
    a = sorted(v for v in values if elapsed(v))
    if not a:
        return '—'
    return ' / '.join((num(median(a)), num(a[math.ceil(.95 * len(a)) - 1]) if len(a) >= 30 else '—', num(a[-1])))


def stream(r):
    """Only monotone, on-screen changes to the answer count. Ignore the final caption."""
    final = r.get('response', '').strip().replace('\n', ' ')
    changes = []
    previous = ''
    time = -1
    if not final or not r.get('observed', True) or not r.get('samples'):
        return [], 'нет видимого текста'
    for stamp, raw in r['samples']:
        if not elapsed(stamp) or stamp < time:
            return [], 'нарушен порядок событий'
        time = stamp
        text = raw.strip()
        if text.startswith((final + ' Luna ', final + ' Источник · ', final + ' Базовое зрение · ')):
            text = final
        if not text or text in ('…', '...') or not final.startswith(text) or not text.startswith(previous):
            return [], 'посторонний или исправленный текст'
        if text != previous:
            changes.append((stamp, len(text)))
            previous = text
    if previous != final:
        return [], 'весь ответ не подтверждён в окне'
    return changes, ''


def visible_rates(changes):
    if not changes:
        return None, None
    t, length = changes[-1]
    pause = max((b[0] - a[0] for a, b in zip(changes, changes[1:])), default=None)
    return length / t if t > 0 else None, pause


def correct(r):
    if not r.get('correct') or not r.get('response', '').strip():
        return False
    if 'expected' not in r:
        return r.get('profile', 0) < 3
    value = r['response'].strip().casefold()
    if r.get('profile', 0) >= 3:
        # A correct number alone is insufficient. Verify the independently
        # generated fixture, the VLM transcription and the local calculation.
        if r.get('state') not in ('image0','image1'):
            return False
        operand = 31 + int(r['state'][-1])
        result = str(operand + 7)
        transcriptions = r.get('synthetic_transcription') or []
        calls = r.get('attempts') or []
        trace = r.get('trace') or {}
        expr = rf'{operand}\s*\+\s*7'
        if (len(calls) != 1 or calls[0].get('purpose') != 'vision'
                or r.get('route') != 'attachment_ocr_vlm_arithmetic'
                or not re.fullmatch(expr + rf'\s*=\s*{result}', value)
                or len(transcriptions) != 1 or not isinstance(transcriptions[0],str)
                or not re.fullmatch(expr + rf'(?:\s*=\s*(?:{result}|\?)?)?', transcriptions[0].strip())
                or not elapsed(calls[0].get('end')) or not elapsed(r.get('paint'))
                or not any(name == 'local_arithmetic' and calls[0]['end'] <= start <= end <= r['paint']
                           for name, start, end in trace.get('intervals', []))):
            return False
        value = result
    return value == str(r['expected']).strip().casefold()


def status(r):
    code = r.get('status', (r.get('trace') or {}).get('outcome', 'ok'))
    if code not in ('timeout','cancelled') and r.get('error'):
        return 'error'
    return code if code in OUTCOME else 'unknown'


def verified(r):
    calls = r.get('attempts', [])
    return bool(calls and all(c.get('confirmed') and c.get('actual_id')
                              and (c.get('server') or {}).get('confirmed', True) for c in calls))


def violations(r):
    if r.get('missing'):
        return ['нет финала после Enter', OUTCOME[status(r)]]
    issues = []
    if status(r) != 'ok':
        issues.append(OUTCOME[status(r)])
    if not r.get('accepted'):
        issues.append('нет подтверждения приёма')
    if not correct(r):
        issues.append('не совпал эталон')
    if not verified(r):
        issues.append('нет подтверждения ОС')
    trace = r.get('trace') or {}
    for c in r.get('attempts', []):
        actual = c.get('actual_id')
        server = c.get('server') or {}
        if actual and ((c.get('selected_id') != actual and c.get('policy') != 'auto')
                       or server.get('alias', actual) != actual):
            issues.append('другая модель')
        if any(k in trace and k in c and c[k] != trace[k] for k in ('request_id', 'epoch', 'chat', 'run_id')):
            issues.append('другое задание')
        elif c.get('confirmed') and any(k in trace and k not in c for k in ('request_id', 'epoch', 'chat', 'run_id')):
            issues.append('нет привязки задания')
        if c.get('state', 'complete') != 'complete':
            issues.append('вызов не завершён')
    if not r.get('matches'):
        issues.append('профиль не подтверждён')
    if r.get('wayland', 'wayland') != 'wayland':
        issues.append('нет Wayland')
    changes, problem = stream(r)
    if problem:
        issues.append(problem)
    # This corpus requires the entire short answer, never a partial word.
    elif correct(r) and (not elapsed(r.get('meaning')) or not math.isclose(r['meaning'], changes[-1][0], abs_tol=1e-6)):
        issues.append('момент верной мысли не подтверждён')
    if not elapsed(r.get('paint')):
        issues.append('нет отрисовки')
    for frame in trace.get('frames', []):
        if 'submitted' in frame and (not elapsed(frame.get('sampled')) or not elapsed(frame['submitted'])
                                     or not 0 <= frame['submitted'] - frame['sampled'] <= 3):
            issues.append('устаревший кадр')
    return list(dict.fromkeys(issues))


def admissible(r):
    return not violations(r)


def attempts(data):
    """The first runner had answer but no submit. Never infer unrecorded Enter events."""
    replies = {r['enter']: r for r in data if r['kind'] == 'answer'}
    submits = {r['enter']: r for r in data if r['kind'] == 'submit'}
    for t in sorted(replies.keys() | submits.keys()):
        row = {**submits.get(t, {}), **replies.get(t, {})}
        if t not in replies:
            terminal = next((e['kind'] for e in data if e['kind'] in ('timeout', 'cancelled', 'error')
                             and e.get('enter', t) == t and e.get('at', t) >= t), 'unknown')
            row.update(missing=True, status=terminal, correct=False, paint=None, meaning=None, attempts=[])
        if 'load' not in row:
            # Infer only from actual observations close to this attempt.
            end = replies.get(t, data[-1]).get('at', t)
            readings = [m for m in data if m['kind'] == 'load' and t - 1 <= m['at'] <= end]
            row['load'] = ('pressure' if any(m.get('pressure') for m in readings) else
                           'ordinary' if readings else 'unknown')
        yield row


def key(r):
    return (r['build'], NAMES[r['profile']], r['mode'], r['state'], r.get('requested_pause'), r['load'])


def label(group):
    sha, name, mode, state, delay, load = group
    return ' · '.join([sha[:8], name, mode, state, num(delay), LOAD.get(load, 'неизвестна')])


def reason(r):
    problems = violations(r)
    if elapsed(r.get('meaning')) and r['meaning'] > (3 if r['profile'] >= 3 else 1):
        problems.append('мысль позже срока')
    if r['profile'] < 3 and elapsed(r.get('paint')) and r['paint'] > 2:
        problems.append('финал позже 2 с')
    return ', '.join(problems) or 'в срок'


def table(headers, rows):
    print('| ' + ' | '.join(headers) + ' |')
    print('|' + '---|' * len(headers))
    for row in rows:
        print('| ' + ' | '.join(str(x).replace('|', ' / ') for x in row) + ' |')
    print()


def report(folder):
    groups = defaultdict(list)
    files = []
    observed = {}
    measured_seconds = 0.0
    runs, rows, cpu, stops, picker, paths = [], [], [], [], [], []
    for f in sorted(folder.glob('*.jsonl')):
        with f.open(encoding='utf-8') as source:
            data = [json.loads(line) for line in source if line.strip()]
        if not data:
            continue
        run = data[0]['run_id'][:8]
        if not all(r['run_id'] == data[0]['run_id'] and r['build'] == data[0]['build'] for r in data):
            raise ValueError(f'В файле {f.name} смешаны запуски или ревизии')
        load = [r for r in data if r['kind'] == 'load']
        if load:
            peak = max((r['temp'] for r in load if elapsed(r.get('temp'))), default='—')
            mem = max((r['pss_kb'] for r in load if elapsed(r.get('pss_kb'))), default=None)
            outcome = ('защита' if any(r['kind'] == 'abort' for r in data) else
                       'завершено' if data[-1]['kind'] == 'end' else 'неизвестно')
            measured_seconds += data[-1].get('duration',0)
            runs.append([f.stem, run, data[0]['build'][:10], num(data[-1].get('duration')), peak,
                         f'{mem/1048576:.2f}' if mem else '—', outcome])
        ready = next((r for r in data if r['kind'] == 'ready'), {})
        for r in data:
            if r['kind'] == 'file_test':
                trace = r['trace']
                files.append([run,r['step'],trace['chat'][:8],trace['kind'],trace['calls'],
                              num(r.get('verified')),num(trace.get('ttft')),num(r.get('seen')),
                              num(r.get('paint')),r.get('response','—'),'да' if r['passed'] else 'нет'])
            if r['kind'] == 'picker':
                proof = r['proof']
                durations = {k:end-start for k,start,end in r['intervals']}
                picker.append([run, r['sequence'], NAMES[r['profile']], proof['pid'], num(r['ready']),
                               num(durations.get('verify_model')), num(durations.get('server_load')),
                               'да' if proof.get('confirmed') else 'нет'])
            if r['kind'] == 'cpu':
                proof = ready.get('proof') or {}
                cpu.append([run, NAMES[r['profile']], r['arm'], r['n'], num(r['elapsed']), num(rate([r])),
                            'да' if proof.get('confirmed') else 'нет'])
            if r['kind'] == 'cancel':
                trace = r['trace']
                call = next(iter(reversed(trace.get('inference', []))), {})
                before = trace.get('cancel_at')
                def delta(k):
                    return num(call[k] - before) if elapsed(before) and elapsed(call.get(k)) else '—'
                follow = next((a for a in data if a['kind'] == 'answer' and a.get('stop') == r['stop']), {})
                same = '—' if not follow.get('pid') else 'да' if follow['pid'] == r.get('pid') else 'нет'
                stops.append([run, r['stage'], delta('slot_free'), delta('idle_confirmed'), same,
                              num(follow['enter'] - r['stop']) if follow else '—', num(follow.get('meaning')),
                              'да' if follow and admissible(follow) else 'нет'])
        for r in attempts(data):
            groups[key(r)].append(r)
            if load:
                observed[(run,r['state'])] = (r,mem)
            changes, _ = stream(r)
            speed, pause = visible_rates(changes)
            paint = r.get('paint')
            total = r['enter'] - r['boot'] + paint if elapsed(paint) and 'boot' in r else None
            calls = r.get('attempts', [])
            def join_counts(k):
                return ' + '.join(str(c.get(k, '—')) for c in calls) or '—'
            t = r.get('ready')
            phase = num(t-r['boot']) if elapsed(t) and 'boot' in r else '—'
            wait = num(r['enter']-t) if elapsed(t) else '—'
            paths.append([run, r['state'], r.get('expected','—'), r.get('response','—'), phase, wait,
                          join_counts('template_tokens'), join_counts('cache_n'), join_counts('prompt_n'),
                          join_counts('predicted_n')])
            rows.append([run, NAMES[r['profile']], r['state'], r.get('chars', '—'), num(r.get('meaning')),
                         num(paint), num((r.get('trace') or {}).get('ready')), num(total), num(rate(r.get('attempts', []))),
                         num(speed), num(pause), reason(r)])

    print('# Измерения dev25.1\n')
    print('Время в секундах. Идентификаторы запусков сокращены до восьми символов. В исходных JSONL есть полные SHA и run_id. Пик PSS относится ко всему дереву процессов пробы.\n')
    print(f'В {len(runs)} блоках суммарно {measured_seconds:.3f} с, включая ожидание внутри блоков. Срабатываний защиты — {sum(x[-1]=="защита" for x in runs)}.\n')
    # Keep the headline comparison reproducible. IDs are fixed for this release.
    headline = []
    for idx,(old,trial) in enumerate([('880e25fc','e19d1187'),(None,'9ea98983'),
                                     ('18e80ad8','520f2421'),(None,'3d8ba4fe'),(None,'8bedda36')]):
        state = 'image0' if idx >= 3 else 'ready'
        if (trial,state) not in observed:
            continue
        r,mem = observed[trial,state]
        control = observed.get((old,state),({},None))[0]
        assert r['profile'] == idx
        ok = admissible(r)
        first = num(r['meaning']) if ok else '—'
        full = max(r['meaning'],r['paint']) if ok else r.get('paint')
        headline.append([NAMES[idx],trial,num(control.get('meaning'))+' → '+first,
                         num(control.get('paint'))+' → '+num(full),num(rate(r['attempts'])),
                         f"{int(ok and r['meaning'] <= (3 if idx >= 3 else 1))}/1",
                         f'{mem/1048576:.2f}' if mem else '—'])
    if headline:
        print('Первая проба после ready для текста, фото по требованию для базового зрения, опыт с областью изображения для Max Vision. В сводном финале учтён более поздний из двух моментов — обнаружение ответа в окне и последний Paint. У Medium показано время неверного ответа. На dev25 отсутствует новая проверка ОС.\n')
        table(['Профиль','ID','Мысль','Полный ответ','ток/с','В срок','ГиБ'],headline)
    table(['Проба', 'ID', 'Вершина', 'Длит.', 'Пик °C', 'PSS ГиБ', 'Исход'], runs)
    print('## Ответы в окне\n')
    print('Мысль — время из журнала до первого полного слова или проверенного числа. Отдельно показан последний Paint. Столбец «Проверка» объясняет отказы в зачёте. Время неверного финала также приведено. Отсчёт от окна начинается при создании Window и включает все предыдущие действия и паузы.\n')
    table(['ID', 'Профиль', 'Этап', 'Знаков', 'Мысль', 'Финал', 'Снова готова', 'От окна', 'ток/с',
           'зн/с', 'Макс. пауза', 'Проверка'], rows)
    print('Знаков в секунду — длина видимого ответа без подписи, делённая на время от Enter до появления всего текста. Пауза — максимальный интервал между изменениями текста в окне. При нарушении порядка фрагментов эти показатели не вычисляются. Скорость на коротком ответе не подтверждает устойчивый темп.\n')
    print('## Ответы, этапы и счётчики\n')
    print('Время до готовности текстового сервера отсчитывается от создания окна. Интервал до Enter после готовности включает паузы, подготовку и все более ранние действия в том же окне. Для фото ответ содержит вычисление, счётчики относятся только к распознаванию VLM. Служебные токены могут входить в predicted_n.\n')
    table(['ID', 'Этап', 'Эталон', 'Ответ', 'Окно → ready', 'Ready → Enter', 'Вход', 'cache_n', 'prompt_n', 'predicted_n'], paths)
    if files:
        print('## Тестовая папка и возврат в чат\n')
        print('Проверка записи следует за fsync и чтением с диска. Вывод — первый фрагмент в рабочем потоке, окно — подтверждённое наблюдение текста. Это отдельные проверки инструментов.\n')
        table(['ID','Шаг','Чат','Маршрут','LLM','Проверка записи','Вывод','Окно','Paint','Ответ','Успех'],files)
    if picker:
        print('## Смена профиля без генерации\n')
        print('Шаг 0 от создания окна. Последующие шаги от выбора модели. При возврате сервер заново проверяется по ОС. Прочерк в SHA-256 означает отсутствие отдельного интервала чтения всего файла.\n')
        table(['ID', 'Шаг', 'Профиль', 'PID', 'Готовность', 'SHA-256', 'Запуск сервера', 'ОС'], picker)
    counts, timings = [], []
    for group, rs in groups.items():
        valid = [r for r in rs if admissible(r)]
        visual = rs[0]['profile'] >= 3
        timely = sum(r['meaning'] <= (3 if visual else 1) for r in valid)
        full = '—' if visual else str(sum(max(r['paint'], r['meaning']) <= 2 for r in valid))
        good = sum(correct(r) for r in rs)
        codes = Counter(status(r) for r in rs)
        counts.append([label(group), len(rs), sum(bool(r.get('accepted')) for r in rs), good, f'{timely}/{len(rs)}',
                       f'{timely}/{good}' if good else '—', full, sum(not verified(r) for r in rs),
                       codes['error'], sum(bool(r.get('missing')) for r in rs), codes['cancelled'], codes['timeout'], codes['unknown']])
        worst = max((r for r in rs if elapsed(r.get('paint'))), key=lambda r:r['paint'], default=None)
        timings.append([label(group), stats(r['meaning'] for r in valid), stats(r.get('phrase') for r in valid),
                        stats(r.get('paint') for r in rs), stats((r.get('trace') or {}).get('ready') for r in rs),
                        worst['run_id'][:8] if worst else '—', reason(worst) if worst else 'нет отрисовки'])
    print('## Приёмка по состояниям\n')
    print('Все — ответы и отправки без финала. Верно — совпадение с эталоном. Для зачёта требуются подтверждённые веса, правильный профиль и непротиворечивая последовательность видимых фрагментов. Срок для короткой мысли 1 с, для фото 3 с. Для полного текста учитываются и появление слова, и последний Paint.\n')
    table(['SHA · профиль · режим · состояние · пауза · нагрузка', 'Все', 'Принято', 'Верно', 'В срок / все',
           'В срок / верно', 'Целиком ≤2 с', 'Без ОС', 'Ошибки', 'Без финала', 'Отмены', 'Тайм-ауты', 'Неизв.'], counts)
    print('«Без финала» означает, что есть submit без answer. Пропуски могут также относиться к тайм-аутам или неизвестным исходам. В ранних журналах без submit нельзя восстановить недостающие отправки. Нагрузка в этих журналах взята из ближайших отсчётов мониторинга. Физическая видимость не установлена.\n')
    print('Для каждого времени приведены медиана, p95 при 30 и более наблюдениях и максимум. Мысль и фраза учитывают только подтверждённые ответы. Для финала и готовности приведены все доступные времена. Причина у худшего ID описывает наблюдаемое отклонение.\n')
    table(['Группа', 'Мысль', 'Фраза', 'Финал', 'Готовность', 'Худший ID', 'Проверка финала'], timings)
    if stops:
        print('## Намеренные отмены\n')
        print('Release и idle отсчитываются от регистрации отмены в Job, новый Enter — от клика Stop. Время мысли отсчитывается от нового Enter. Следующий ответ входит в основную таблицу.\n')
        print(f'Отмен зарегистрировано {len(stops)}. Следующие ответы прошли проверку содержания и привязки в {sum(x[-1]=="да" for x in stops)} случаях. Допуск показывается отдельно от попадания в срок.\n')
        table(['ID', 'Фаза', 'Release', 'Idle', 'PID тот же', 'Новый Enter', 'Мысль', 'Допуск'], stops)
    if cpu:
        print('## Изолированные пробы HTTP с заданной длиной\n')
        table(['ID', 'Профиль', 'Маска', 'Запрошено', 'Длительность', 'ток/с', 'ОС'], cpu)


if __name__ == '__main__':
    from io import StringIO
    from contextlib import redirect_stdout
    buffer = StringIO()
    with redirect_stdout(buffer):
        report(Path(sys.argv[1]))
    print(buffer.getvalue().rstrip())
