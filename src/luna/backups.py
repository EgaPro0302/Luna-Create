"""Consistent snapshots. Restore only with the profile closed."""
from contextlib import closing
from datetime import datetime
import sqlite3
from pathlib import Path
import tempfile


def validate(db):
    if db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
        raise ValueError('Нарушена целостность SQLite')
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Повреждены связи в базе')


def snapshot(db,path):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)/'copy'
        with closing(sqlite3.connect(stage)) as dest:
            db.backup(dest)
            validate(dest)
        stage.chmod(0o600)
        stage.replace(path)


def backup(folder,tag='manual'):
    path = folder/'history.sqlite3'
    target = folder/'backups'/(datetime.now().strftime('%Y%m%d-%H%M%S-%f-')+tag+'.sqlite3')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        snapshot(db,target)
    return target


def restore(folder,source):
    from .storage import database
    folder = Path(folder)
    path = folder/'history.sqlite3'
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)/path.name
        with closing(sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)) as db:
            validate(db)
            db.execute('SELECT id,title,updated FROM chats LIMIT 0')
            db.execute('SELECT id,chat,role,body,source FROM messages LIMIT 0')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version>=2:
                db.execute('SELECT id,kind,title,body,due,done FROM materials LIMIT 0')
                db.execute('SELECT message,meta FROM evidence LIMIT 0')
                db.execute('SELECT path,collection,category,added FROM catalog LIMIT 0')
            if version>=3:
                db.execute('SELECT material,folder,tags,archived FROM organization LIMIT 0')
                db.execute('SELECT material,snapshot,created FROM revisions LIMIT 0')
                db.execute('SELECT fact,origin,body,category,created FROM fact_log LIMIT 0')
            snapshot(db,stage)
        with closing(database(Path(tmp))) as check:
            validate(check)
        if path.exists():
            backup(folder,'before-restore')
        if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            raise ValueError('База занята или остался журнал SQLite')
        stage.chmod(0o600)
        stage.replace(path)


if __name__=='__main__':
    import sys
    from PySide6.QtCore import QLockFile
    root = Path(sys.argv[1]).resolve()
    folder = Path(sys.argv[2]).resolve()
    if folder!=root and folder.parent!=root/'projects':
        sys.exit('Укажи папку профиля или проекта')
    lock = QLockFile(str(root/'luna.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        sys.exit('Закрой Luna перед восстановлением')
    restore(folder,sys.argv[3])
    print('Восстановлено',folder)
