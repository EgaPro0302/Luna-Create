"""Linux process evidence. Never persist paths, prompt tokens or server output."""
from contextlib import ExitStack,contextmanager
import json
import os
from pathlib import Path
import socket
import struct
from .file_tools import stamp

LITE_SHA='6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'

def expected(model):
    from . import qwen35 as q
    from .config import MODEL,LARGER_MODEL,LARGER_SHA
    from .vision import NAME,WEIGHTS
    return {MODEL:[LITE_SHA],LARGER_MODEL:[LARGER_SHA],q.PROFILE:[q.MODEL.sha],
            q.VISION:[q.MODEL.sha,q.PROJECTOR.sha],NAME:[x[1] for x in WEIGHTS]}[model]

@contextmanager
def pinned(paths,revision):
    # The child opens the inherited descriptors. A rename between verification
    # and llama.cpp opening the model cannot redirect it to another inode.
    with ExitStack() as stack:
        streams=[stack.enter_context(p.open('rb')) for p in paths]
        if tuple(stamp(os.fstat(f.fileno())) for f in streams)!=revision:
            raise ValueError('Веса изменились после проверки.')
        yield tuple(f.fileno() for f in streams)

def peer(sock,pid):
    actual,uid,_=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if actual!=pid or uid!=os.getuid():
        raise ValueError('Сокет принадлежит другому процессу.')

def mapped(proc):
    files=set()
    backend=set()
    for line in (proc/'maps').read_text().splitlines():
        _,_,_,device,inode,*path=line.split(maxsplit=5)
        # On btrfs the device in maps can be the superblock's device,
        # while stat returns the subvolume device. Resolve the mapped name
        # and require both the maps inode and the full pinned revision.
        if path and path[0].endswith('.gguf'):
            try:
                revision=stamp(Path(path[0]).stat())
                if revision[1]==int(inode):files.add(revision)
            except OSError:pass
        if path and 'libggml-cpu-' in path[0]:
            backend.add(Path(path[0]).name)
    return files,sorted(backend)

def attest(e,revision,fds,props):
    proc=Path(f'/proc/{e.process.pid}')
    args=(proc/'cmdline').read_bytes().decode().strip('\0').split('\0')
    fdpaths=[f'/proc/self/fd/{fd}' for fd in fds]
    flags={'-m':fdpaths[0],'-a':e.model,'-c':str(e.requested),'-np':'1','--host':e.sock,'-t':str(e.running_threads)}
    if len(fds)>1:flags['--mmproj']=fdpaths[1]
    if (args!=e.process.args or any(args[args.index(k)+1]!=v for k,v in flags.items())
            or props.get('model_path')!=fdpaths[0] or props.get('total_slots')!=1
            or bool(props.get('modalities',{}).get('vision'))!=(len(fds)>1)):
        raise ValueError('Фактическая конфигурация сервера отличается от запроса.')
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(.5)
        s.connect(e.sock)
        peer(s,e.process.pid)
    files,backend=mapped(proc)
    weights=[]
    for fd,rev,digest in zip(fds,revision,expected(e.model),strict=True):
        if stamp((proc/'fd'/str(fd)).stat())!=rev:
            raise ValueError('Процесс открыл другие веса.')
        weights.append(dict(sha256=digest,stamp=rev,mapped=rev in files,read_by_pid=rev in e.loaded))
    reasoning=args[args.index('--reasoning')+1] if '--reasoning' in args else None
    kwargs=json.loads(args[args.index('--chat-template-kwargs')+1]) if '--chat-template-kwargs' in args else {}
    return dict(pid=e.process.pid,start_ticks=int((proc/'stat').read_text().rsplit(')',1)[1].split()[19]),
                socket_inode=os.stat(e.sock).st_ino,alias=e.model,context=e.requested,
                backend=backend,engine=props.get('build_info'),weights=weights,
                threads=e.running_threads,batch=int(args[args.index('--threads-batch')+1]) if '--threads-batch' in args else None,
                thinking_off=reasoning=='off',thinking_default_off=reasoning=='off' or kwargs.get('enable_thinking') is False,
                per_request_thinking=reasoning=='auto' and '--reasoning-budget' in args,
                no_repack='--no-repack' in args,
                confirmed=bool(backend and all(w['mapped'] or w['read_by_pid'] for w in weights)))

def check(e):
    if not e.proof:return
    proc=Path(f'/proc/{e.process.pid}')
    if (e.process.poll() is not None or e.proof['pid']!=e.process.pid or e.model!=e.proof['alias']
            or e.proof['socket_inode']!=os.stat(e.sock).st_ino
            or int((proc/'stat').read_text().rsplit(')',1)[1].split()[19])!=e.proof['start_ticks']
            or tuple(stamp(p.stat()) for p in e.weight_paths)!=e.identity[-1]):
        raise ValueError('Сменились процесс, сокет или веса. Отправка остановлена.')

@contextmanager
def observe_projector(e,fds,revision):
    """Some projector backends read and close the GGUF before readiness."""
    from threading import Event,Thread
    e.loaded=set()
    if len(fds)==1:
        yield
        return
    proc=Path(f'/proc/{e.process.pid}')
    end=Event()
    def observe():
        while not end.wait(.03):
            try:
                for fd in (proc/'fd').iterdir():
                    if int(fd.name) in fds:continue
                    if stamp(fd.stat())==revision[-1]:
                        info=(proc/'fdinfo'/fd.name).read_text().splitlines()
                        if any(row.startswith('pos:') and int(row.split()[1])>0 for row in info):
                            e.loaded.add(revision[-1])
                            return
            except (OSError,ValueError):continue
    worker=Thread(target=observe,daemon=True)
    worker.start()
    try:yield
    finally:
        end.set()
        worker.join()
