"""Schema SQLite, versione 1.

Un database per installazione: tutti i progetti nella stessa base, con
`project_id` come discriminante. `brain_index` è FTS5 e viene popolato in M2c.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    author        TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    settings_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS documents (
    id            TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    rev_counter   INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS documents_project ON documents(project_id);

CREATE TABLE IF NOT EXISTS sections (
    id          TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    parent_id   TEXT REFERENCES sections(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    collapsed   INTEGER NOT NULL DEFAULT 0,
    bookmarked  INTEGER NOT NULL DEFAULT 0,
    deleted     INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sections_document_order
    ON sections(document_id, parent_id, order_index);

CREATE TABLE IF NOT EXISTS blocks (
    id          TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_id  TEXT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL,
    type        TEXT NOT NULL,
    text        TEXT NOT NULL DEFAULT '',
    attrs_json  TEXT NOT NULL DEFAULT '{}',
    deleted     INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS blocks_section_order
    ON blocks(section_id, order_index);
CREATE INDEX IF NOT EXISTS blocks_document
    ON blocks(document_id);

CREATE TABLE IF NOT EXISTS assets (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    sha256     TEXT NOT NULL,
    rel_path   TEXT NOT NULL,
    mime       TEXT NOT NULL DEFAULT '',
    width      INTEGER,
    height     INTEGER,
    caption    TEXT NOT NULL DEFAULT '',
    alt        TEXT NOT NULL DEFAULT '',
    prompt     TEXT NOT NULL DEFAULT '',
    origin     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(project_id, sha256)
);
CREATE INDEX IF NOT EXISTS assets_project ON assets(project_id);

CREATE TABLE IF NOT EXISTS revisions (
    id               TEXT PRIMARY KEY,
    document_id      TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    created_at       TEXT NOT NULL,
    actor            TEXT NOT NULL,
    kind             TEXT NOT NULL,
    base_revision_id TEXT REFERENCES revisions(id) ON DELETE SET NULL,
    schema_version   INTEGER NOT NULL,
    snapshot         BLOB NOT NULL,
    summary          TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS revisions_document_created
    ON revisions(document_id, created_at DESC);

CREATE TABLE IF NOT EXISTS sources (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind           TEXT NOT NULL,
    title          TEXT NOT NULL,
    origin_path    TEXT,
    stored_path    TEXT,
    sha256         TEXT,
    mime           TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'ready',
    extracted_text TEXT,
    metadata_json  TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sources_project ON sources(project_id, created_at);

CREATE TABLE IF NOT EXISTS sessions (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at   TEXT,
    summary    TEXT NOT NULL DEFAULT '',
    last_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS sessions_project ON sessions(project_id, started_at);

CREATE TABLE IF NOT EXISTS messages (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    agent      TEXT,
    content    TEXT NOT NULL,
    meta_json  TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_session_created
    ON messages(session_id, created_at);

CREATE VIRTUAL TABLE IF NOT EXISTS brain_index USING fts5(
    project_id UNINDEXED,
    ref_kind   UNINDEXED,
    ref_id     UNINDEXED,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def now_iso_us() -> str:
    """Timestamp con microsecondi: serve a ordinare le revisioni ravvicinate."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def apply_schema(conn: sqlite3.Connection) -> None:
    """Crea le tabelle se mancano e registra la versione. Idempotente."""
    with conn:
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, now_iso()),
        )
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])
