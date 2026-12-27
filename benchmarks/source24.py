"""Independent audit of saved public test evidence. Uses no browser profile or Luna API."""
import hashlib,html,json,re
from pathlib import Path
from urllib.request import urlopen,Request
from datetime import datetime,timezone

trace=Path(__file__).resolve().parents[1]/'docs/release/dev24/wayland-70a8674.jsonl'
rows={r['id']:r for r in map(json.loads,trace.read_text().splitlines()) if 'id' in r}
for i,index,marker,host in (
    (8,'https://developer.blender.org/docs/release_notes/','current stable release','developer.blender.org'),
    (11,'https://krita.org/en/download/','Download','krita.org')):
    lines=rows[i]['evidence']['report'].splitlines()
    notes=lines[-1]
    assert notes.startswith('https://'+host+'/')
    version=lines[0].split()[1]
    key=lines[0].split()[0]+' '+version
    for url in (index,notes):
        with urlopen(Request(url,headers={'User-Agent':'Luna/0.3 (https://github.com/EgaPro0302/Luna-Create)'}),timeout=12) as stream:
            assert stream.geturl()==url
            raw=stream.read(2000000)
        text=' '.join(html.unescape(re.sub('<[^>]*>',' ',raw.decode())).split())
        if url==notes:
            assert key in text
            assert all(line[2:] in text for line in lines if line.startswith('• '))
        else:
            assert (key.rsplit('.',1)[0]+' (current stable release' if i==8 else marker+' '+key) in text
        print(json.dumps(dict(case=i,url=url,verified=datetime.now(timezone.utc).isoformat(),
                              sha256=hashlib.sha256(raw).hexdigest())),flush=True)
