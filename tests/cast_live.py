"""Manual KDE integration. Never save or print frame data."""
import subprocess
from PySide6.QtGui import QImage
result = subprocess.run(['/usr/bin/python3','-I','src/luna/portal.py'],input=b'\n',stdout=subprocess.PIPE,timeout=115)
assert result.returncode==0,result.returncode
image=QImage.fromData(result.stdout.partition(b'\n')[2])
assert not image.isNull()
print('PipeWire',image.width(),image.height())
