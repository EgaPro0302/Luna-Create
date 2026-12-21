"""Local history and additive migrations from 0.1."""
import sqlite3
from pathlib import Path


def database(folder):
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder/'history.sqlite3'
    existing = file.exists()
    db = sqlite3.connect(file, timeout=8)
    db.execute('PRAGMA foreign_keys=ON')
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if version > 1:
        db.close()
        raise RuntimeError('База создана более новой версией Luna.')
    if existing and version == 0:
        backup = folder/'history-0.1.sqlite3'
        if not backup.exists():
            dest = sqlite3.connect(backup)
            try:
                db.backup(dest)
                if dest.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError('Ошибка проверки резервной копии истории.')
            finally:
                dest.close()
    db.executescript("""
    BEGIN;
    CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, chat INTEGER REFERENCES chats ON DELETE CASCADE,
        role TEXT, body TEXT, source TEXT);
    CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY, value TEXT);
    CREATE INDEX IF NOT EXISTS chat_messages ON messages(chat,id);
    CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, category TEXT NOT NULL,
        body TEXT NOT NULL UNIQUE, updated TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS digests(chat INTEGER REFERENCES chats ON DELETE CASCADE,
        last_id INTEGER, body TEXT, PRIMARY KEY(chat,last_id));
    CREATE TABLE IF NOT EXISTS attachments(chat INTEGER REFERENCES chats ON DELETE CASCADE,
        path TEXT NOT NULL, PRIMARY KEY(chat,path));
    CREATE TABLE IF NOT EXISTS drafts(chat INTEGER PRIMARY KEY REFERENCES chats ON DELETE CASCADE,
        text TEXT NOT NULL);
    COMMIT;
    """)
    if version == 0:
        with db:
            db.execute("""INSERT OR IGNORE INTO facts(category,body)
                SELECT 'Обо мне',value FROM preferences WHERE key='notes' AND trim(value)!=''""")
            db.execute('PRAGMA user_version=1')
    return db
