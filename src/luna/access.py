"""Local, revocable capabilities. Never persist file contents or frames."""
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QSettings
from .file_tools import ACTIONS,validate_root


def level(tool):
    if tool in ('trash_file','get_desktop_screenshot','permanent_delete','bulk','install'):
        return 2
    return 1 if tool in ACTIONS else 3


class Access:
    def __init__(self, folder):
        self.file = str(Path(folder)/'access.ini')

    def settings(self):
        return QSettings(self.file,QSettings.IniFormat)

    def grant(self, root):
        root = validate_root(root)
        stat = root.stat()
        self.settings().setValue('ordinary',f'{stat.st_dev}:{stat.st_ino}:{root}')

    def revoke(self):
        self.settings().remove('ordinary')

    def allows(self, root, tool):
        if not root or level(tool)!=1:
            return False
        try:
            stat = validate_root(root).stat()
            return self.settings().value('ordinary','')==f'{stat.st_dev}:{stat.st_ino}:{root}'
        except (OSError,ValueError):
            return False

    def record(self, action, path, status):
        settings = self.settings()
        rows = settings.value('journal',[],type=list)
        rows.append(f'{datetime.now():%d.%m %H:%M:%S}  {action}  ·  {path}  ·  {status}')
        settings.setValue('journal',rows[-200:])
        settings.sync()
