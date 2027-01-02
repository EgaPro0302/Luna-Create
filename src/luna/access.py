"""Local, revocable capabilities. Never persist file contents or frames."""
from datetime import datetime
import json
from pathlib import Path
from threading import RLock

from PySide6.QtCore import QSettings
from .file_tools import ACTIONS,validate_root

FILE_GROUPS = ('list','read','write')
CATEGORIES = FILE_GROUPS + ('browser','media','control','screen','network')
PUBLIC_ACTIONS = set(ACTIONS.values()) | {
    'Управление','Анализ экрана','Поиск по страницам PDF','Копирование документа',
    'Навык','Повторная проверка','Проверка исходника','Список рабочего стола',
    'План','Сортировка','Распаковка','Откат'}
PUBLIC_STATES = {'Выполнено','Прерван','Не завершено','Неполный обход','Неполный поиск',
                 'Запрос обработан','Ошибка','Отменено','Отклонено','Запрещено','Включено','Выключено'}


def level(tool):
    if tool in ('trash_file','get_desktop_screenshot','permanent_delete','bulk','install'):
        return 2
    return 1 if tool in ACTIONS else 3


def identity(path):
    stat = validate_root(path).stat()
    return f'{stat.st_dev}:{stat.st_ino}:{path}'


class Access:
    def __init__(self, folder):
        self.generation = 0
        self.file = str(Path(folder)/'access.ini')
        self._lock = RLock()
        self._temporary = {}

    def settings(self):
        return QSettings(self.file,QSettings.IniFormat)

    def grant(self, root, groups=FILE_GROUPS):
        revision = identity(root)
        with self._lock:
            prefs = self.settings()
            self.generation += 1
            prefs.setValue('ordinary',revision)
            prefs.setValue('fileGroups',','.join(groups))
            prefs.sync()

    def revoke(self):
        with self._lock:
            self.generation += 1
            self._temporary.clear()
            settings = self.settings()
            settings.remove('ordinary')
            self._save(r for r in self._stored() if r['mode']=='deny')

    def _stored(self):
        rows = json.loads(self.settings().value('permissions26','[]',type=str))
        if (not isinstance(rows,list) or any(
                not isinstance(r,dict) or r.get('category') not in CATEGORIES or
                r.get('mode') not in ('allow','deny') or
                not all(isinstance(r.get(k),str) and r[k] for k in ('app','scope'))
                for r in rows)):
            raise ValueError('Не удалось прочитать права.')
        return rows

    def _save(self,rows):
        prefs = self.settings()
        prefs.setValue('permissions26',json.dumps(list(rows),ensure_ascii=False))
        prefs.sync()
        if prefs.status()!=QSettings.NoError:
            raise OSError('Не удалось сохранить права.')

    def rules(self):
        with self._lock:
            return [{k:v for k,v in row.items() if k!='revision'}
                    for row in [*self._stored(),*self._temporary.values()]]

    def set_rule(self,category,mode,app='*',scope='*',task=''):
        """File capabilities bind to one directory identity. Denials win on overlap."""
        if category not in CATEGORIES or mode not in ('allow','deny','once','task','remove'):
            raise ValueError('Проверь категорию и срок разрешения.')
        if mode=='task' and not task:
            raise ValueError('Укажи задачу для этого разрешения.')
        key = (category,str(app).strip().casefold(),str(scope))
        if not all(key):
            raise ValueError('Укажи приложение и область или *.')
        if category in FILE_GROUPS and key[2]!='*' and not Path(key[2]).is_absolute():
            raise ValueError('Укажи абсолютный путь к папке.')
        if category in FILE_GROUPS and key[1] not in ('luna','*'):
            raise ValueError('Для встроенных файловых операций укажи luna или *.')
        if category not in FILE_GROUPS and key[2]!='*':
            raise ValueError('Укажи область * для этой категории.')
        row = dict(category=category,app=key[1],scope=key[2],mode=mode,
                   task=str(task) if mode=='task' else '')
        if category in FILE_GROUPS and mode not in ('deny','remove'):
            if key[2]=='*':
                raise ValueError('Для файлов укажи точную папку.')
            row['revision'] = identity(key[2])
        with self._lock:
            self.generation += 1
            rows = [r for r in self._stored() if (r['category'],r['app'],r['scope'])!=key]
            self._temporary.pop(key,None)
            if mode in ('allow','deny'):
                rows.append(row)
            elif mode!='remove':
                self._temporary[key] = row
            self._save(rows)

    def clear_task(self,task):
        with self._lock:
            for key,row in list(self._temporary.items()):
                if row['mode']=='task' and row['task']==str(task):
                    del self._temporary[key]
                    self.generation += 1

    def decision(self,category,app='*',scope='*',task='',consume=False):
        from .trace26 import active
        result = self._decision(category,app,scope,task,consume)
        if (row := active.get()) is not None and category in CATEGORIES:
            row.rules.add(category+'='+{True:'allow',False:'deny',None:'policy'}[result])
        return result

    def _decision(self,category,app,scope,task,consume):
        """Return None for the legacy policy. Only consume at the operation boundary."""
        if category not in CATEGORIES:
            return False
        aliases={'org.mozilla.firefox':'firefox','firefox-esr':'firefox','org.kde.dolphin':'dolphin',
                 'org.kde.kate':'kate','com.visualstudio.code':'code','vs code':'code',
                 'org.chromium.chromium':'chromium','com.google.chrome':'google-chrome'}
        app=aliases.get(str(app).casefold(),str(app).casefold())
        with self._lock:
            if self.preset=='deny' or self.preset=='read' and category not in ('list','read','screen'):
                return False
            scope = str(scope)
            task = str(task or '')
            matched = None
            for row in [*self._stored(),*self._temporary.values()]:
                if row['category']!=category:
                    continue
                if aliases.get(row['app'],row['app']) not in ('*',app):
                    # An unknown handler must not evade a narrower denial.
                    if app!='*' or row['mode']!='deny':
                        continue
                mode = row['mode']
                area = row['scope']
                if area not in ('*',scope):
                    if (mode=='deny' and category in FILE_GROUPS and
                            (Path(area).is_relative_to(scope) or Path(scope).is_relative_to(area))):
                        return False
                    continue
                if mode=='deny':
                    return False
                if mode=='task' and (not task or row['task'] not in (task,'next')):
                    continue
                if category in FILE_GROUPS:
                    try:
                        if row.get('revision')!=identity(scope):
                            return False
                    except (OSError,ValueError):
                        return False
                if matched is None or matched['mode']=='once':
                    matched = row
            if matched is None:
                return None
            if consume:
                if matched['mode']=='once':
                    del self._temporary[category,matched['app'],matched['scope']]
                elif matched['mode']=='task':
                    matched['task'] = task
            return True

    @property
    def preset(self):
        return self.settings().value('preset','custom')

    def blocked(self,tool):
        return self.preset=='deny' or (self.preset=='read' and tool not in
            ('list_directory','search_files','read_file','search_content','get_desktop_screenshot'))

    def allows(self, root, tool):
        if self.blocked(tool) or not root or level(tool)!=1:
            return False
        try:
            revision = identity(root)
            prefs = self.settings()
            groups = prefs.value('fileGroups','list,read,write').split(',')
            group = ('list' if tool in ('list_directory','search_files') else
                     'read' if tool in ('read_file','search_content') else 'write')
            verdict = self.decision(group,'luna',root)
            if verdict is False:
                return False
            # Probes in legacy code run repeatedly. They must never grant a
            # temporary capability implicitly, e.g. while drawing a preview.
            if verdict and any(r['category']==group and r['mode']=='allow'
                               and r['app'] in ('*','luna') and r['scope']==str(root)
                               for r in self._stored()):
                return True
            return group in groups and prefs.value('ordinary','')==revision
        except (OSError,ValueError):
            return False

    def clear_journal(self):
        with self._lock:
            self.settings().remove('journal')

    def record(self, action, path, status):
        # Even a basename or a status produced by an adapter may contain a
        # private URL, clipboard data or text from a document.
        action = action if action in PUBLIC_ACTIONS else 'Операция'
        status = status if status in PUBLIC_STATES else 'Без подтверждения'
        with self._lock:
            settings = self.settings()
            rows = settings.value('journal',[],type=list)
            rows.append(f'{datetime.now():%d.%m %H:%M:%S}  {action}  ·  {status}')
            settings.setValue('journal',rows[-200:])
            settings.sync()
