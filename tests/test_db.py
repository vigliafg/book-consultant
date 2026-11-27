from __future__ import annotations

import sqlite3

import pytest

from book_consultant.db import SCHEMA_VERSION, apply_schema, now_iso, open_database


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")
    return {row["name"] for row in rows}


@pytest.fixture()
def conn(tmp_path):
    connection = open_database(tmp_path / "test.db")
    yield connection
    connection.close()


def test_creates_all_tables(conn):
    expected = {
        "schema_migrations",
        "projects",
        "documents",
        "sections",
        "blocks",
        "assets",
        "revisions",
        "sources",
        "sessions",
        "messages",
        "brain_index",
    }
    assert expected <= _tables(conn)


def test_schema_version(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_pragmas(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_apply_schema_is_idempotent(conn):
    apply_schema(conn)
    apply_schema(conn)
    rows = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert rows == 1


def test_foreign_keys_are_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO documents (id, project_id, title) VALUES ('d1', 'missing', 'x')"
        )


def test_cascade_delete(conn):
    at = now_iso()
    conn.execute(
        "INSERT INTO projects (id, name, created_at, updated_at) VALUES ('p1','Libro',?,?)",
        (at, at),
    )
    conn.execute("INSERT INTO documents (id, project_id, title) VALUES ('d1','p1','Doc')")
    conn.execute(
        "INSERT INTO sections (id, document_id, order_index, title, updated_at)"
        " VALUES ('s1','d1',0,'Capitolo',?)",
        (at,),
    )
    conn.execute(
        "INSERT INTO blocks (id, document_id, section_id, order_index, type, updated_at)"
        " VALUES ('b1','d1','s1',0,'paragraph',?)",
        (at,),
    )
    conn.execute("DELETE FROM projects WHERE id = 'p1'")
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sections").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM blocks").fetchone()[0] == 0


def test_fts5_italian_search(conn):
    conn.execute(
        "INSERT INTO brain_index (project_id, ref_kind, ref_id, text)"
        " VALUES ('p1','section','s1','La città invisibile e le sue strade')"
    )
    rows = conn.execute(
        "SELECT ref_id FROM brain_index WHERE brain_index MATCH ?", ("citta",)
    ).fetchall()
    assert [row["ref_id"] for row in rows] == ["s1"]


def test_fts5_scoped_by_project(conn):
    conn.execute(
        "INSERT INTO brain_index (project_id, ref_kind, ref_id, text)"
        " VALUES ('p1','section','s1','versione uno')"
    )
    conn.execute(
        "INSERT INTO brain_index (project_id, ref_kind, ref_id, text)"
        " VALUES ('p2','section','s2','versione due')"
    )
    rows = conn.execute(
        "SELECT ref_id FROM brain_index WHERE brain_index MATCH ? AND project_id = ?",
        ("versione", "p2"),
    ).fetchall()
    assert [row["ref_id"] for row in rows] == ["s2"]
