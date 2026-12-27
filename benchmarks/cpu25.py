"""Isolated CPU trials. All names are public test profiles."""
import json,sys,os,time
from pathlib import Path
from luna.config import profiles
from luna.engine import Engine
from luna.vision import NAME,describe,encode
from luna.qwen35 import VISION
from luna.metrics import current,Trace
from luna.resources import memory,GIB
from PySide6.QtGui import QGuiApplication,QImage,QPainter,QFont
app=QGuiApplication([])
models=[*profiles(),NAME,VISION]
def guard():
    for d in Path('/sys/class/hwmon').glob('hwmon*'):
        if (d/'name').read_text().strip()=='coretemp' and max(int(x.read_text()) for x in d.glob('temp*_input'))>=90000:
            raise SystemExit('temperature')
    if memory()['MemAvailable']<3*GIB:raise SystemExit('memory')
def snap(pid):
    ticks=Path(f'/proc/{pid}/stat').read_text().split()
    return (int(ticks[13])+int(ticks[14]))/os.sysconf('SC_CLK_TCK')
def run(i,batch,threads,round_id,n):
    guard()
    e=Engine(model=models[i],limit=8192 if i<3 else 4096)
    e.batch=batch
    e.threads=threads
    try:
        start=time.monotonic()
        e.start()
        pid=e.process.pid
        lib=next((Path(x.split()[-1]).name for x in Path(f'/proc/{pid}/maps').read_text().splitlines() if 'libggml-cpu' in x),None)
        ready=time.monotonic()-start
        with e.client() as c:
            for j in range(n):
                guard()
                t=Trace()
                token=current.set(t)
                cpu=snap(pid)
                before=time.monotonic()
                if i<3:
                    prompt=[(200+j*1000+k)%26000 for k in range(512)]
                    r=c.post('/completion',json=dict(prompt=prompt,n_predict=64,ignore_eos=True,temperature=0,cache_prompt=False)).raise_for_status().json()
                    m=r['timings']
                    ok=m['predicted_n']==64
                else:
                    image=QImage(640,384,QImage.Format_RGB32)
                    image.fill(0xffffffff)
                    p=QPainter(image)
                    p.setFont(QFont('DejaVu Sans',24))
                    num=str(374+j*13)
                    p.drawText(210,205,'Код '+num)
                    p.end()
                    reply=describe(c,encode(image),'Напиши только число рядом со словом Код.',model=e.model)
                    ok=reply.strip(' .\n')==num
                    m=t.inference[-1]
                current.reset(token)
                print(json.dumps(dict(profile=i,batch=batch,threads=threads,trial=round_id,case=j,ready=ready,lib=lib,elapsed=time.monotonic()-before,cpu=snap(pid)-cpu,ok=ok,**{k:m.get(k) for k in ('prompt_n','cache_n','prompt_ms','predicted_n','predicted_ms')})),flush=True)
    finally:e.close()

if __name__=='__main__':
    for i in map(int,sys.argv[1:] or range(5)):
        for idx,b in enumerate((4,8,8,4)):
            run(i,b,4,idx,2 if i>=3 else 1)
