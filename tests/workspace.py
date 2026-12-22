"""Real window, PDF scan, personal memory, multi-format export and restart."""
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from PySide6.QtWidgets import QApplication,QFileDialog
from PySide6.QtCore import QSettings,QTimer
from pypdf import PdfReader
from luna.config import available_models
from luna.ui import ASSETS, Window
from test_documents_plus import make_pdf


def wait():
    start = time.monotonic()
    while w.job or w.export_job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start < 180
    app.processEvents()


app = QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
print('Platform',app.platformName(),flush=True)
beats = []
timer = QTimer()
timer.timeout.connect(lambda:beats.append(time.monotonic()))
timer.start(40)
for model in available_models():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = QSettings(str(root/'window.ini'),QSettings.IniFormat)
        config.setValue('model',model)
        config.setValue('output',1024)
        config.sync()
        path = root/'маяк.pdf'
        make_pdf(path,9,True)
        w = Window(root)
        w.show()
        try:
            wait()
            assert w.engine.model==model and w.engine.output==1024
            print(model,w.state.text(),flush=True)
            assert not w.notice.text()
            w.input.setPlainText('Запомни: Мой любимый цвет — бирюзовый.')
            w.send()
            w.set_files([str(path)])
            w.input.setPlainText('Назови мой любимый цвет из памяти и номер северного маяка из документа.')
            beats.clear()
            w.send()
            wait()
            print(w.history[-1],len(beats),max(b-a for a,b in zip(beats,beats[1:])),flush=True)
            role,answer,source = w.history[-1]
            assert role=='assistant' and 'стр. 9 (OCR)' in source
            assert len(beats)>10
            for ext in ('.md','.pdf'):
                output = root/('экспорт'+ext)
                with patch.object(QFileDialog,'getSaveFileName',return_value=(str(output),'(*'+ext+')')):
                    w.export_btn.click()
                    wait()
                text = output.read_text() if ext=='.md' else ''.join(p.extract_text() for p in PdfReader(output).pages)
                assert 'маяк.pdf' in text and '7319' in text
            w.close()
            app.processEvents()
            w = Window(root)
            w.show()
            wait()
            assert w.history[-1][1]==answer and w.paths()==[str(path)]
            assert 'бирюзов' in answer.lower() and '7319' in answer
        finally:
            w.close()
            wait()
