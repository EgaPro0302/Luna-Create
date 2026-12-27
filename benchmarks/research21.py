"""Public topics only. No user profile."""
from desktop_p0 import Engine,setup,ask,Path
from tempfile import TemporaryDirectory
from time import monotonic
with TemporaryDirectory() as tmp:
    e=Engine(Path(tmp))
    setup(e,e.folder)
    try:
        for term in ('Wayland','как поднять порядочность в Доте'):
            start=monotonic()
            result,src=ask(e,'В браузере найди, '+term+', изучи хотя бы пять сайтов')
            print(term,src,round(monotonic()-start,2),result.splitlines()[0])
            print([s for s in result.splitlines() if s.startswith('https://')])
    finally:
        e.close()
