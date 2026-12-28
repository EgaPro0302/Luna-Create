"""Pause synthetic tests on pressure, never alter power settings."""
import json,sys,time
def cool(window,app):
    load=window.engine.resources.load
    if not load.pressure:return
    print(json.dumps(dict(pause=True,cpu=load.cpu,temp=load.cpu_temp,gpu=load.gpu,available=load.available)),file=sys.stderr,flush=True)
    start=time.monotonic()
    while True:
        app.processEvents()
        elapsed=time.monotonic()-start
        load=window.engine.resources.load
        if elapsed>=15 and not load.pressure and (load.cpu_temp or 0)<75:return
        if elapsed>=90:raise SystemExit('persistent pressure')
        time.sleep(.05)
