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
    if version > 3:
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
    if existing and version==1:
        from .backups import snapshot
        snapshot(db,folder/'backups'/'before-0.2.sqlite3')
    if existing and version==2:
        from .backups import backup
        backup(folder,'before-schema-3')
    if existing and version==3:
        from datetime import date
        from .backups import snapshot
        target = folder/'backups'/f'{date.today()}.sqlite3'
        if not target.exists():
            snapshot(db,target)
    db.executescript("""
    BEGIN;
    CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS task_state(
        chat INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, revision INTEGER NOT NULL, state TEXT NOT NULL,
        updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(chat,kind));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, chat INTEGER REFERENCES chats ON DELETE CASCADE,
        role TEXT, body TEXT, source TEXT);
    CREATE TABLE IF NOT EXISTS response_metrics(
        message INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS file_receipts(
        message INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        root TEXT NOT NULL, path TEXT NOT NULL, revision TEXT NOT NULL);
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
    CREATE TABLE IF NOT EXISTS evidence(message INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE,meta TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS bookmarks(message INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS pins(chat INTEGER PRIMARY KEY REFERENCES chats ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY,kind TEXT,title TEXT,body TEXT,due TEXT,done INTEGER);
    CREATE TABLE IF NOT EXISTS catalog(path TEXT PRIMARY KEY,collection TEXT,category TEXT,added TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS organization(material INTEGER PRIMARY KEY REFERENCES materials ON DELETE CASCADE,
        folder TEXT DEFAULT '', tags TEXT DEFAULT '', archived INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY, material INTEGER REFERENCES materials ON DELETE CASCADE,
        snapshot TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS fact_log(id INTEGER PRIMARY KEY, fact INTEGER REFERENCES facts ON DELETE CASCADE,
        category TEXT, body TEXT, origin TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    COMMIT;
    """)
    if version == 0:
        with db:
            db.execute("""INSERT OR IGNORE INTO facts(category,body)
                SELECT 'Обо мне',value FROM preferences WHERE key='notes' AND trim(value)!=''""")
    if version<3:
        with db:
            db.execute('PRAGMA user_version=3')
    return db


def claim_request(folder, request_id):
    """Commit before dispatch. Never retry an ambiguous operation on restart."""
    import hashlib
    from contextlib import closing
    if not isinstance(request_id,str) or not 0<len(request_id)<=256:
        raise ValueError('Недопустимый идентификатор запроса.')
    token = hashlib.sha256(request_id.encode()).digest()
    try:
        with closing(sqlite3.connect(Path(folder)/'requests.sqlite3',timeout=5)) as db,db:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('CREATE TABLE IF NOT EXISTS claimed(token BLOB PRIMARY KEY) WITHOUT ROWID')
            if not db.execute('INSERT OR IGNORE INTO claimed VALUES(?)',(token,)).rowcount:
                raise ValueError('Этот запрос уже был принят. Проверь результат перед повтором.')
    except sqlite3.Error as exc:
        raise ValueError('Не удалось зарегистрировать запрос. Действие отменено.') from exc
