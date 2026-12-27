"""Use an isolated clipboard backend only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import Qt,QMimeData,QUrl
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w=Window(Path(tmp))
    w.show()
    try:
        while w.job:
            app.processEvents()
        image=QImage(160,120,QImage.Format_RGB32)
        image.fill(Qt.red)
        app.clipboard().setImage(image)
        QTest.keyClick(w.input,Qt.Key_V,Qt.ControlModifier)
        name,=w.paths()
        assert Path(name).is_file()
        path=Path(tmp)/'моя копия.webp'
        assert image.save(str(path),'WEBP')
        mime=QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        w.input.insertFromMimeData(mime)
        assert w.paths()==[name,str(path)]
        w.set_files([str(path)])
        assert not Path(name).exists()
        w.set_files([])
        assert path.is_file()
        w.input.setPlainText('Сколько будет 1+2?')
        w.send()
        while w.job:
            app.processEvents()
        assert '3' in w.history[-1][1] and 'математика' in w.history[-1][2]
        print('Paste, WebP, remove and text-only submit OK')
    finally:
        w.close()
