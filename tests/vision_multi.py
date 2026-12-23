"""Real local llama-server, synthetic in-memory images. No KDE access."""
import base64
from pathlib import Path
from time import monotonic
from PySide6.QtGui import QImage
from PySide6.QtCore import QBuffer, QIODevice
from luna.vision import describe, NAME, verify
from luna.engine import Engine


def photo(color):
    image = QImage(640, 360, QImage.Format_RGB32)
    image.fill(color)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    assert image.save(buf, 'PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.data()).decode()


verify(lambda: False)
engine = Engine(limit=4096, model=NAME)
try:
    for n in (2,3):
        engine.start()
        if n == 2:
            pid = engine.process.pid
        assert engine.process.pid == pid
        start = monotonic()
        with engine.client() as client:
            result = describe(client, [photo(c) for c in ('red','blue','green')[:n]],
                              'Перечисли цвета кадров по порядку. Только цвета.')
        rss = next(s for s in Path(f'/proc/{pid}/status').read_text().splitlines() if s.startswith('VmRSS'))
        print(n, pid, round(monotonic()-start,2), rss, result, flush=True)
finally:
    engine.close()
