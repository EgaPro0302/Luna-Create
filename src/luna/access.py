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
        self.generation = 0
        self.file = str(Path(folder)/'access.ini')

    def settings(self):
        return QSettings(self.file,QSettings.IniFormat)

    def grant(self, root, groups=('list','read','write')):
        root = validate_root(root)
        stat = root.stat()
        prefs = self.settings()
        self.generation += 1
        prefs.setValue('ordinary',f'{stat.st_dev}:{stat.st_ino}:{root}')
        prefs.setValue('fileGroups',','.join(groups))

    def revoke(self):
        self.generation += 1
        self.settings().remove('ordinary')

    @property
    def preset(self):
        return self.settings().value('preset','custom')

    def blocked(self,tool):
        return self.preset=='deny' or (self.preset=='read' and tool not in
            ('list_directory','search_files','read_file','search_content','get_desktop_screenshot'))

    def allows(self, root, tool):
        if self.blocked(tool):
            return False
        if not root or level(tool)!=1:
            return False
        try:
            stat = validate_root(root).stat()
            prefs = self.settings()
            groups = prefs.value('fileGroups','list,read,write').split(',')
            group = ('list' if tool in ('list_directory','search_files') else
                     'read' if tool in ('read_file','search_content') else 'write')
            return group in groups and prefs.value('ordinary','')==f'{stat.st_dev}:{stat.st_ino}:{root}'
        except (OSError,ValueError):
            return False

    def record(self, action, path, status):
        settings = self.settings()
        rows = settings.value('journal',[],type=list)
        rows.append(f'{datetime.now():%d.%m %H:%M:%S}  {action}  ·  {path}  ·  {status}')
        settings.setValue('journal',rows[-200:])
        settings.sync()
