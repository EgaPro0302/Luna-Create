"""Measure refusal latency under simulated RAM pressure using installed 3B weights."""
import math
import resource
import statistics
import time
from unittest.mock import patch

from luna.config import LARGER_MODEL, LARGER_FILE, LARGER_SIZE
from luna.engine import Engine
from luna.resources import GIB

if not LARGER_FILE.is_file() or LARGER_FILE.stat().st_size != LARGER_SIZE:
    raise SystemExit("Для сравнения нужна установленная модель 3B.")

samples = []
cpu = time.process_time()
with patch('luna.resources.memory', return_value={'MemAvailable': GIB}), patch('subprocess.Popen') as spawn:
    for _ in range(10):
        engine = Engine(model=LARGER_MODEL)
        try:
            start = time.perf_counter_ns()
            engine.start()
        except ValueError as exc:
            if 'RAM' not in str(exc):
                raise
            samples.append((time.perf_counter_ns()-start)/1e6)
        else:
            raise AssertionError('Expected low RAM refusal')
        finally:
            engine.close()
    spawn.assert_not_called()
print(f'n={len(samples)} p50={statistics.median(samples):.3f} ms '
      f'p95={sorted(samples)[math.ceil(.95*len(samples))-1]:.3f} ms '
      f'CPU={time.process_time()-cpu:.3f} s maxRSS={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} KiB children=0')
