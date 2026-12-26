"""Small monochrome paths rendered by Qt at the display scale."""
from functools import lru_cache
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QIcon,QPixmap

PATHS = {
    'sidebar':'M3 4H21V20H3Z M10 4V20',
    'project':'M3 6H9L11 8H21V19H3Z M3 11H21',
    'search':'M16 16L21 21 M18 11A7 7 0 1 1 4 11A7 7 0 1 1 18 11',
    'new':'M12 5V19M5 12H19',
    'settings':'M3 7H8M12 7H21M3 17H13M17 17H21 M8 5H12V9H8Z M13 15H17V19H13Z',
    'attach':'M8 13L15 6Q17 4 19 6Q21 8 19 10L10 19Q7 22 4 19Q1 16 4 13L14 3 M8 13Q6 16 9 16L16 9',
    'screen':'M3 4H21V16H3Z M12 16V20 M8 20H16',
    'file':'M5 3H14L19 8V21H5Z M14 3V8H19 M9 12H15 M9 16H13',
    'export':'M4 15V20H20V15 M12 3V15 M7 10L12 15L17 10',
    'copy':'M8 8H20V21H8Z M4 16V3H16',
}


@lru_cache(maxsize=24)
def icon(name,dark=False):
    color = '#231c35' if dark else '#c3bdd5'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48">'
           f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.7" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap()
    pix.loadFromData(QByteArray(svg.encode()),'SVG')
    return QIcon(pix)
