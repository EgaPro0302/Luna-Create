"""Read-only Linux telemetry. No hardware controls and no external commands."""
from dataclasses import dataclass
import os
from pathlib import Path
from threading import Event,Thread
from time import monotonic

GIB = 1024**3


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''


def number(path):
    try:
        return int(read(path))
    except ValueError:
        return None


def memory():
    return {row.split(':')[0]:int(row.split()[1])*1024 for row in read(Path('/proc/meminfo')).splitlines()
            if row.startswith(('MemTotal:','MemAvailable:'))}


@dataclass(frozen=True)
class Load:
    cpu: float | None = None
    cpu_temp: float | None = None
    gpu: int | None = None
    gpu_temp: float | None = None
    vram: int | None = None
    available: int | None = None
    total: int | None = None
    luna_cpu: float = 0
    rss: int = 0

    @property
    def pressure(self):
        return (max(self.cpu_temp or 0,self.gpu_temp or 0)>=85 or (self.cpu or 0)>=90
                or (self.gpu or 0)>=95 or self.available is not None and self.available<3*GIB)


class ResourceManager:
    def __init__(self,engine):
        self.engine = engine
        self.load = Load()
        self.active = None
        self.last = None
        self.previous = None
        self.end = Event()
        self.thread = Thread(target=self.run,name='luna-monitor',daemon=True)

    def begin(self,name):
        self.active = name,monotonic()

    def finish(self):
        if self.active:
            name,start = self.active
            self.last = name,monotonic()-start
            self.active = None

    def close(self):
        self.end.set()

    def sample(self):
        cpu_temp = gpu_temp = gpu = vram = None
        for sensor in Path('/sys/class/hwmon').glob('hwmon*'):
            chip = read(sensor/'name')
            if chip not in ('coretemp','k10temp','zenpower','amdgpu','nouveau','i915','xe'):
                continue
            values = [n/1000 for f in sensor.glob('temp*_input') if (n:=number(f)) and 0<n<150000]
            if values:
                if chip in ('coretemp','k10temp','zenpower'):
                    cpu_temp = max(values)
                else:
                    gpu_temp = max(values)
        for card in Path('/sys/class/drm').glob('card[0-9]*'):
            if '-' in card.name:
                continue
            device = card/'device'
            busy = number(device/'gpu_busy_percent')
            if busy is not None:
                gpu = max(gpu or 0,busy)
            total = number(device/'mem_info_vram_total')
            used = number(device/'mem_info_vram_used')
            if total and used is not None:
                vram = total-used
        now = monotonic()
        stats = list(map(int,read(Path('/proc/stat')).splitlines()[0].split()[1:9]))
        total,idle = sum(stats),sum(stats[3:5])
        ticks = {}
        rss = 0
        pids = {os.getpid()}
        for f in Path('/proc/self/task').glob('*/children'):
            pids.update(map(int,read(f).split()))
        for pid in pids:
            row = read(Path('/proc',str(pid),'stat')).rsplit(')',1)[-1].split()
            if len(row)>21:
                ticks[pid] = int(row[11])+int(row[12])
                rss += int(row[21])*os.sysconf('SC_PAGE_SIZE')
        cpu,luna = None,0
        if self.previous:
            t,all_ticks,unused,old = self.previous
            if total>all_ticks:
                cpu = 100*(1-(idle-unused)/(total-all_ticks))
            consumed = sum(max(0,n-old.get(pid,n)) for pid,n in ticks.items())
            luna = 100*consumed/os.sysconf('SC_CLK_TCK')/max(.001,now-t)
        self.previous = now,total,idle,ticks
        ram = memory()
        return Load(cpu,cpu_temp,gpu,gpu_temp,vram,ram.get('MemAvailable'),ram.get('MemTotal'),luna,rss)

    def run(self):
        while not self.end.is_set():
            try:
                self.load = self.sample()
                if self.engine.screen:
                    self.engine.screen.set_pressure(self.load.pressure)
            except (OSError,ValueError,IndexError):
                self.load = Load()
            self.end.wait(2 if self.active or self.engine.screen and self.engine.screen.source else 5)

    def summary(self):
        def show(value,unit):
            return 'н/д' if value is None else f'{value:.0f}{unit}'
        s = self.load
        status = 'Экономия ресурсов' if s.pressure else 'Обычная нагрузка'
        task = self.active
        last = self.last
        if task:
            status += f' · {task[0]} {monotonic()-task[1]:.1f} с'
        elif last:
            status += f' · {last[0]} за {last[1]:.1f} с'
        return (f"{status}\nCPU {show(s.cpu,'%')} · {show(s.cpu_temp,' °C')}   GPU {show(s.gpu,'%')} · {show(s.gpu_temp,' °C')}\n"
                f"Свободно RAM {show(s.available/GIB if s.available is not None else None,' ГиБ')} · "
                f"VRAM {show(s.vram/GIB if s.vram is not None else None,' ГиБ')}\n"
                f"Luna · {s.luna_cpu:.0f}% CPU (100% на ядро) · RSS {s.rss/GIB:.2f} ГиБ\n"
                'н/д — показатель недоступен')
