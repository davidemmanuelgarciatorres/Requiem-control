"""SQLite con migraciones versionadas (PRAGMA user_version). Solo consultas parametrizadas."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS: list[str] = [
    # 1 — esquema inicial
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin','moderador','editor')),
        active INTEGER NOT NULL DEFAULT 1,
        failed_logins INTEGER NOT NULL DEFAULT 0,
        locked_until TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    );
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        actor_id INTEGER,
        action TEXT NOT NULL,
        target_type TEXT,
        target_id TEXT,
        detail TEXT
    );
    CREATE TABLE reports (
        id INTEGER PRIMARY KEY,
        public_ref TEXT NOT NULL UNIQUE,
        followup_hash TEXT NOT NULL UNIQUE,
        state_code TEXT NOT NULL,
        municipality_enc BLOB,
        locality_enc BLOB,
        incident_date TEXT NOT NULL,
        category TEXT NOT NULL,
        description_enc BLOB NOT NULL,
        urgency TEXT NOT NULL,
        victims_at_risk INTEGER NOT NULL,
        status TEXT NOT NULL,
        suggested_category TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        closed_at TEXT
    );
    CREATE INDEX ix_reports_status ON reports(status);
    CREATE TABLE report_history (
        id INTEGER PRIMARY KEY,
        report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
        status TEXT NOT NULL,
        public_note_enc BLOB,
        internal_note_enc BLOB,
        actor_id INTEGER,
        at TEXT NOT NULL
    );
    CREATE TABLE evidence (
        id INTEGER PRIMARY KEY,
        report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
        stored_name TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        mime TEXT NOT NULL,
        size INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        metadata_stripped INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE documents (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        publisher TEXT NOT NULL,
        source_type TEXT NOT NULL,
        doc_type TEXT,
        source_url TEXT,
        published_on TEXT,
        sha256 TEXT NOT NULL UNIQUE,
        pages INTEGER NOT NULL,
        is_demo INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER,
        created_at TEXT NOT NULL
    );
    CREATE TABLE document_pages (
        document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        page INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (document_id, page)
    );
    CREATE VIRTUAL TABLE document_fts USING fts5(text, document_id UNINDEXED, page UNINDEXED,
        tokenize = 'unicode61 remove_diacritics 2');
    CREATE TABLE verifications (
        id INTEGER PRIMARY KEY,
        slug TEXT NOT NULL UNIQUE,
        claim TEXT NOT NULL,
        speaker TEXT NOT NULL,
        speaker_role TEXT,
        claim_date TEXT NOT NULL,
        venue_type TEXT NOT NULL,
        original_source_url TEXT NOT NULL,
        original_source_title TEXT NOT NULL,
        claim_kind TEXT NOT NULL,
        period_checked TEXT,
        statistics_compared TEXT,
        contradictions TEXT,
        rating TEXT,
        summary TEXT,
        analysis TEXT,
        status TEXT NOT NULL DEFAULT 'borrador',
        is_demo INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        published_at TEXT
    );
    CREATE TABLE verification_sources (
        id INTEGER PRIMARY KEY,
        verification_id INTEGER NOT NULL REFERENCES verifications(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        url TEXT NOT NULL,
        publisher TEXT NOT NULL,
        source_type TEXT NOT NULL,
        locator TEXT,
        accessed_on TEXT NOT NULL,
        excerpt TEXT
    );
    CREATE TABLE verification_revisions (
        id INTEGER PRIMARY KEY,
        verification_id INTEGER NOT NULL REFERENCES verifications(id) ON DELETE CASCADE,
        snapshot TEXT NOT NULL,
        actor_id INTEGER,
        at TEXT NOT NULL
    );
    CREATE TABLE transparency_records (
        id INTEGER PRIMARY KEY,
        entity TEXT NOT NULL,
        concept TEXT NOT NULL,
        category TEXT NOT NULL,
        period TEXT NOT NULL,
        amount REAL NOT NULL,
        unit TEXT NOT NULL,
        source_title TEXT NOT NULL,
        source_url TEXT NOT NULL,
        locator TEXT,
        notes TEXT,
        is_demo INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        UNIQUE (entity, concept, period, source_url)
    );
    CREATE TABLE alerts (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        issuer TEXT NOT NULL,
        kind TEXT NOT NULL,
        state_code TEXT,
        issued_on TEXT NOT NULL,
        expires_on TEXT,
        url TEXT NOT NULL,
        summary TEXT,
        is_demo INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    );
    """,
]

_lock = threading.Lock()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA secure_delete = ON")  # sobrescribe con ceros lo borrado
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def migrate(self) -> int:
        with _lock, self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for index, script in enumerate(MIGRATIONS[version:], start=version + 1):
                conn.executescript("BEGIN;" + script + f"PRAGMA user_version = {index};COMMIT;")
            return conn.execute("PRAGMA user_version").fetchone()[0]
