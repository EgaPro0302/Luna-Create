"""Only the exact, known synthetic source below ever runs."""
from desktop_p0 import setup,ask,Engine,Path
import subprocess,sys,tempfile
original='def route(key):\n    if key=="alt-tab":\n        return "wrong"\n'
def verify(source):
    assert source in (original,original.replace('"wrong"',"'alt-tab'"))
    return subprocess.run([sys.executable,'-I','-S','-c',source+'assert route("alt-tab")=="alt-tab"'],
                          timeout=5,stderr=subprocess.DEVNULL).returncode
with tempfile.TemporaryDirectory() as t:
    root=Path(t)/'projects'
    folder=root/'Luna'
    folder.mkdir(parents=True)
    file=folder/'desktop.py'
    file.write_text(original)
    engine=Engine(Path(t))
    setup(engine,root)
    engine.access.grant(root)
    try:
        assert verify(file.read_text())==1
        report,_=ask(engine,'Открой проект Luna, посмотри, почему не работает Alt+Tab, и предложи исправление')
        assert 'desktop.py:3' in report and file.read_text()==original
        engine.approve.return_value=True
        ask(engine,'В проверенном файле desktop.py замени return «wrong» на «alt-tab»')
        assert verify(file.read_text())==0
        print('Fixture before 1, after 0. Review unchanged. PASS')
    finally:
        engine.close()
