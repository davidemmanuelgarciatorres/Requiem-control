"""SQLite: una conexión con candado. Un solo usuario y operaciones cortas; no hace falta más."""

import json
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

Row = dict[str, Any]

# Cada elemento es una migración; nunca se edita una publicada, se añade otra.
MIGRATIONS: list[str] = [
    """
    CREATE TABLE sessions(id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL, last_seen TEXT NOT NULL, revoked_at TEXT);
    CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE secrets(name TEXT PRIMARY KEY, cipher BLOB NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE conversations(id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
      summary_upto INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE runs(id TEXT PRIMARY KEY, conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
      kind TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, provider TEXT, model TEXT, tier TEXT,
      state TEXT NOT NULL, steps INTEGER NOT NULL DEFAULT 0, cost REAL NOT NULL DEFAULT 0, error TEXT,
      tainted INTEGER NOT NULL DEFAULT 0, client_key TEXT UNIQUE,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, finished_at TEXT);
    CREATE INDEX runs_status ON runs(status, updated_at);
    CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT,
      conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
      run_id TEXT, role TEXT NOT NULL, text TEXT NOT NULL, meta TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
    CREATE INDEX messages_conv ON messages(conversation_id, id);
    CREATE TABLE actions(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
      tool_use_id TEXT NOT NULL, tool TEXT NOT NULL, input TEXT NOT NULL, status TEXT NOT NULL,
      risk TEXT NOT NULL, runs_on TEXT NOT NULL, reason TEXT, result TEXT, created_at TEXT NOT NULL,
      expires_at TEXT, decided_by TEXT, finished_at TEXT, UNIQUE(run_id, tool_use_id));
    CREATE INDEX actions_status ON actions(status, created_at);
    CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL,
      event TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE TABLE errors(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, component TEXT NOT NULL,
      message TEXT NOT NULL);
    CREATE TABLE usage(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, run_id TEXT, purpose TEXT NOT NULL,
      provider TEXT NOT NULL, model TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
      cache_read INTEGER NOT NULL, cache_write INTEGER NOT NULL, cost REAL NOT NULL, estimated INTEGER NOT NULL);
    CREATE INDEX usage_ts ON usage(ts);
    CREATE TABLE cache(key TEXT PRIMARY KEY, value TEXT NOT NULL, expires_at TEXT NOT NULL,
      hits INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE memories(id TEXT PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL, content TEXT NOT NULL,
      status TEXT NOT NULL, source TEXT NOT NULL, conflicts TEXT NOT NULL DEFAULT '[]',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE VIRTUAL TABLE memories_fts USING fts5(ref UNINDEXED, body, tokenize="unicode61 remove_diacritics 2");
    CREATE TABLE vectors(ref TEXT PRIMARY KEY, model TEXT NOT NULL, vec BLOB NOT NULL);

    CREATE TABLE projects(id TEXT PRIMARY KEY, title TEXT NOT NULL, goal TEXT NOT NULL, status TEXT NOT NULL,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE tasks(id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
      parent_id TEXT REFERENCES tasks(id) ON DELETE CASCADE, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL, priority INTEGER NOT NULL, due TEXT, estimate_hours REAL, position INTEGER NOT NULL,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, done_at TEXT);
    CREATE TABLE task_deps(task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      depends_on TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, PRIMARY KEY(task_id, depends_on));

    CREATE TABLE documents(id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, mime TEXT NOT NULL,
      status TEXT NOT NULL, error TEXT, text TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
      project_id TEXT REFERENCES projects(id) ON DELETE SET NULL, sha256 TEXT NOT NULL, file TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE chunks(id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
      seq INTEGER NOT NULL, text TEXT NOT NULL);
    CREATE VIRTUAL TABLE chunks_fts USING fts5(ref UNINDEXED, body, tokenize="unicode61 remove_diacritics 2");
    CREATE TABLE doc_links(a TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
      b TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, label TEXT NOT NULL, PRIMARY KEY(a, b));

    CREATE TABLE research(id TEXT PRIMARY KEY, title TEXT NOT NULL, question TEXT NOT NULL,
      report TEXT, version INTEGER NOT NULL DEFAULT 0, history TEXT NOT NULL DEFAULT '[]',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE sources(id TEXT PRIMARY KEY, research_id TEXT NOT NULL REFERENCES research(id) ON DELETE CASCADE,
      n INTEGER NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL, publisher TEXT NOT NULL, author TEXT, year TEXT,
      accessed_at TEXT NOT NULL, text TEXT NOT NULL, full_text INTEGER NOT NULL, credibility TEXT NOT NULL,
      UNIQUE(research_id, url));

    CREATE TABLE events(id TEXT PRIMARY KEY, title TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
      location TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE TABLE reminders(id TEXT PRIMARY KEY, text TEXT NOT NULL, due_at TEXT NOT NULL, repeat TEXT,
      status TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL,
      body TEXT NOT NULL, ref TEXT, created_at TEXT NOT NULL, read_at TEXT);
    CREATE TABLE jobs(id TEXT PRIMARY KEY, title TEXT NOT NULL, prompt TEXT NOT NULL, next_run TEXT, repeat TEXT,
      enabled INTEGER NOT NULL, max_cost REAL NOT NULL, last_run_id TEXT, created_at TEXT NOT NULL);
    """,
    # 2: qué dispositivo pidió cada tarea; solo ese ejecuta sus acciones locales.
    "ALTER TABLE runs ADD COLUMN device TEXT;",
    # 3: buscar en lo hablado, y hasta dónde se ha revisado cada conversación. Lo anterior a esto se busca, no se revisa.
    """
    CREATE VIRTUAL TABLE messages_fts USING fts5(ref UNINDEXED, body, tokenize="unicode61 remove_diacritics 2");
    INSERT INTO messages_fts(rowid, ref, body) SELECT id, id, text FROM messages;
    CREATE TRIGGER messages_ai AFTER INSERT ON messages
      BEGIN INSERT INTO messages_fts(rowid, ref, body) VALUES(new.id, new.id, new.text); END;
    CREATE TRIGGER messages_ad AFTER DELETE ON messages
      BEGIN DELETE FROM messages_fts WHERE rowid=old.id; END;
    ALTER TABLE conversations ADD COLUMN learned_upto INTEGER NOT NULL DEFAULT 0;
    UPDATE conversations SET learned_upto=(SELECT COALESCE(MAX(id),0) FROM messages);
    """,
]


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class DB:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._depth = 0
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        path.chmod(0o600)
        self.conn.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "foreign_keys=ON", "busy_timeout=5000", "synchronous=NORMAL"):
            self.conn.execute(f"PRAGMA {pragma}")
        self._migrate()

    def _migrate(self) -> None:
        version = int(self.conn.execute("PRAGMA user_version").fetchone()[0])
        if version > len(MIGRATIONS):
            raise RuntimeError("La base de datos es de una versión más nueva de BOOTHS. Actualiza el servidor.")
        if 0 < version < len(MIGRATIONS):  # antes de tocar datos que ya existen, una copia a la que poder volver
            copy = self.path.parent / "backups" / f"antes-de-v{len(MIGRATIONS)}.db"
            if not copy.exists():
                self.backup(copy)
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            self.conn.executescript(f"BEGIN; {script}; PRAGMA user_version={i}; COMMIT;")

    @contextmanager
    def tx(self) -> Iterator[None]:
        """Transacción reentrante: o entra todo o no entra nada."""
        with self._lock:
            if self._depth == 0:
                self.conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self.conn.execute("ROLLBACK")
                raise
            else:
                self._depth -= 1
                if self._depth == 0:
                    self.conn.execute("COMMIT")

    def all(self, sql: str, *args: Any) -> list[Row]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, *args: Any) -> Row | None:
        with self._lock:
            r = self.conn.execute(sql, args).fetchone()
            return dict(r) if r else None

    def value(self, sql: str, *args: Any) -> Any:
        with self._lock:
            r = self.conn.execute(sql, args).fetchone()
            return r[0] if r else None

    def run(self, sql: str, *args: Any) -> int:
        """Ejecuta y devuelve las filas afectadas."""
        with self._lock:
            return self.conn.execute(sql, args).rowcount

    def insert(self, table: str, row: Row) -> int:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        with self._lock:
            return self.conn.execute(f"INSERT INTO {table}({cols}) VALUES({marks})", tuple(row.values())).lastrowid or 0

    def update(self, table: str, id_: Any, row: Row) -> int:
        sets = ", ".join(f"{k}=?" for k in row)
        return self.run(f"UPDATE {table} SET {sets} WHERE id=?", *row.values(), id_)

    def backup(self, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        dest = sqlite3.connect(target)
        try:
            with self._lock:
                self.conn.backup(dest)
        finally:
            dest.close()
        target.chmod(0o600)

    def close(self) -> None:
        with self._lock:
            self.conn.close()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
