"""Read only the disposable Firefox test session. Return domains, no tab content."""
import ctypes,json
from urllib.parse import urlsplit


def domains(root):
    lib=ctypes.CDLL('liblz4.so.1')
    for f in root.glob('config*/mozilla/firefox/*/sessionstore-backups/recovery.jsonlz4'):
        if not f.resolve().is_relative_to(root.resolve()):
            continue
        data=f.read_bytes()
        n=int.from_bytes(data[8:12],'little')
        if not data.startswith(b'mozLz40\0') or not 1<=n<=16000000:
            continue
        buf=ctypes.create_string_buffer(n)
        if lib.LZ4_decompress_safe(data[12:],buf,len(data)-12,n)!=n:
            continue
        for window in json.loads(buf.raw).get('windows',[]):
            for tab in window['tabs']:
                if tab.get('entries'):
                    entry=tab['entries'][tab['index']-1]
                    yield urlsplit(entry['url']).hostname
