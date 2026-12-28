"""Optional synthetic calibration in an isolated test process. No saved tuning."""
import json,os,sys,subprocess
from pathlib import Path
from unittest.mock import patch
from benchmarks.cpu25 import run

def topology():
    allowed=sorted(os.sched_getaffinity(0))
    cores={}
    for i in allowed:
        p=Path(f'/sys/devices/system/cpu/cpu{i}')
        key=(p/'topology/thread_siblings_list').read_text().strip()
        cores.setdefault(key,(i,int((p/'cpufreq/cpuinfo_max_freq').read_text())))
    assert len(cores)==8 and len(allowed)==12
    speeds={v for _,v in cores.values()}
    assert len(speeds)==2
    perf=[i for i,v in cores.values() if v==max(speeds)]
    assert len(perf)==4
    def mask(items):return hex(sum(1<<i for i in items))
    return mask(perf),mask(i for i,_ in cores.values()),mask(allowed)

if __name__=='__main__':
    p,physical,all_cpus=topology()
    original=subprocess.Popen
    def launch(argv,*args,**kwargs):
        if Path(argv[0]).name=='llama-server':
            argv=[*argv,'--ubatch-size',str(ub),'--batch-size','2048']
            if mask:
                argv+=['--cpu-mask',mask,'--cpu-strict','1','--cpu-mask-batch',all_cpus,'--cpu-strict-batch','0']
        return original(argv,*args,**kwargs)
    base=(4,4,512,None)
    with patch('subprocess.Popen',launch):
        for model in map(int,sys.argv[1:] or range(3)):
            choices=[base,(4,4,512,p),(6,4,512,None),(8,4,512,None),(8,4,512,physical),
                     (4,6,512,None),(4,8,512,None),(4,4,256,None)]
            for index,candidate in enumerate(choices):
                for turn,(threads,batch,ub,mask) in enumerate([base,candidate,candidate,base]):
                    run(model,batch,threads,dict(option=index,turn=turn,ubatch=ub,mask=mask),1)
