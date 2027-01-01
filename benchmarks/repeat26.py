"""One Qt launch per process. Run twice for a pair of successive launches."""
import json
import resource
import runpy
import time
from pathlib import Path
from guard251 import Guard

if __name__ == '__main__':
    with Guard():
        start = time.monotonic()
        runpy.run_path(str(Path(__file__).with_name('accept26.py')), run_name='__main__')
        elapsed = time.monotonic() - start
        usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
        cpu = sum(row.ru_utime + row.ru_stime for row in usage)
        print(json.dumps(dict(kind='process', elapsed=elapsed, cpu_seconds=cpu)))
