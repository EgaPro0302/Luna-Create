"""Desktop entry metadata. System launchers and fixed Flatpak IDs only."""
import configparser
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
import re
from time import monotonic

SYSTEM = Path('/usr/share/applications')


@dataclass(frozen=True)
class Entry:
    path: Path
    names: tuple
    revision: tuple
    trusted: bool
    installation: str = ''


def flatpak_roots():
    home=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')
    return {Path('/var/lib/flatpak/exports/share/applications'):'system',
            home/'flatpak/exports/share/applications':'user'}


def launch_args(item):
    if not verified(item):
        raise ValueError('Ярлык изменился. Повтори выбор.')
    if item.installation:
        return '/usr/bin/flatpak',['run','--'+item.installation,item.path.stem]
    return '/usr/bin/gio',['launch',str(item.path)]


def read(path):
    installation=flatpak_roots().get(path.parent,'')
    source=path
    if installation:
        if not re.fullmatch(r'[A-Za-z][\w-]*(?:\.[\w-]+){2,}',path.stem,re.ASCII):
            return
        base=path.parents[3]/'app'/path.stem
        source=path.resolve(strict=True)
        if not source.is_relative_to(base) or source.name!=path.name:
            return
    elif path.is_symlink():
        return
    stat=source.lstat()
    if not source.is_file() or stat.st_size>131072:
        return
    config = configparser.ConfigParser(interpolation=None,strict=False)
    config.read(source,encoding='utf8')
    data = config['Desktop Entry']
    if (data.get('Type')!='Application' or not data.get('Exec') or
            any(data.getboolean(k,False) for k in ('Hidden','NoDisplay','Terminal'))):
        return
    if installation and data.get('X-Flatpak')!=path.stem:
        return
    names = (data['Name'],data.get('Name[ru]',''),path.stem,path.stem.split('.')[-1],data.get('StartupWMClass',''))
    names = tuple(n for n in names if re.fullmatch(r'[\w .+()-]{3,96}',n))
    trusted = path.parent==SYSTEM and stat.st_uid==0 and not stat.st_mode & 0o022
    return Entry(path,names,(stat.st_dev,stat.st_ino,stat.st_ctime_ns),trusted or bool(installation),installation)


@lru_cache(maxsize=2)
def scan(roots,tick):
    result = {}
    for folder in roots:
        for path in folder.glob('*.desktop'):
            try:
                entry = read(path)
                if entry:
                    result.setdefault(path.stem,entry)
            except (OSError,RuntimeError,ValueError,KeyError,configparser.Error):
                continue
    return result


def entries():
    home = Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')
    return scan((SYSTEM,Path('/var/lib/flatpak/exports/share/applications'),
                 home/'applications',home/'flatpak/exports/share/applications'),int(monotonic()/20))


def verified(item):
    try:
        return bool(item and item.trusted and item==read(item.path))
    except (OSError,RuntimeError,ValueError,KeyError,configparser.Error):
        return False
