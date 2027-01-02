#!/usr/bin/python3 -I
"""Firefox starts this process. No TCP, command execution or persistent page storage."""
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import struct
import sys
import uuid

os.umask(0o077)
root=Path(os.environ['XDG_RUNTIME_DIR'])
if root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:
    sys.exit(1)
path=root/'luna-astra-v1.sock'
lock=(root/'luna-astra-v1.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
path.unlink(missing_ok=True)
server=socket.socket(socket.AF_UNIX)
server.bind(str(path))
server.listen(3)
try:
    while True:
        ready,_,_=select.select([server,0],[],[])
        if 0 in ready:
            break
        client,_=server.accept()
        with client:
            client.settimeout(2)
            try:
                request=json.loads(client.makefile('rb').readline(8192))
                if request['op'] not in ('status','read','back','forward','reload','find','scroll','previous','open','switch','select','play','pause',"probeField","fillField","pageLinks","followLink","formLabels","pageUp","pageDown","observe","focus","visit","verify","firstVideo","stream","lower","raise","mediaPause","mediaPlay","setVolume","nextTrack","youtubePlayer","youtubeTab","closeYoutube","tabList"):
                    continue
                request['nonce']=uuid.uuid4().hex
                payload=json.dumps(request).encode()
                sys.stdout.buffer.write(struct.pack('=I',len(payload))+payload)
                sys.stdout.buffer.flush()
                if not select.select([0],[],[],9)[0]:
                    break
                size,=struct.unpack('=I',sys.stdin.buffer.read(4))
                if size>128000:
                    break
                response=sys.stdin.buffer.read(size)
                if json.loads(response)['nonce']==request['nonce']:
                    client.sendall(response)
            except (OSError,ValueError,TypeError,KeyError):
                continue
finally:
    path.unlink(missing_ok=True)
