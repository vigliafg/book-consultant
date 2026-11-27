"""Indice FTS5 del Second Brain: sezioni e fonti, per progetto.

Una riga per sezione (titolo + testo dei blocchi) e una per fonte (titolo +
testo estratto). L'indice è derivato: si ricostruisce ai checkpoint, dopo un
import o quando cambia una fonte, mai a ogni tasto.
"""

from __future__ import annotations

import re
import sqlite3

_TOKEN_SPLIT = re.compile(r"[^\w]+", re.UNICODE)
MAX_TOKENS = 12


def build_match_query(query: str) -> str | None:
    """Trasforma testo libero in una query FTS5 sicura (token in AND)."""
    tokens = [token for token in _TOKEN_SPLIT.split(query) if len(token) >= 2]
    if not tokens:
        return None
    return " AND ".join(f'"{token}"' for token in tokens[:MAX_TOKENS])


class SearchIndexRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def replace(
        self, project_id: str, ref_kind: str, ref_id: str, text: str
    ) -> None:
        with self.conn:
            self._delete_ref(project_id, ref_kind, ref_id)
            if text.strip():
                self.conn.execute(
                    "INSERT INTO brain_index (project_id, ref_kind, ref_id, text)"
                    " VALUES (?, ?, ?, ?)",
                    (project_id, ref_kind, ref_id, text),
                )

    def delete_ref(self, project_id: str, ref_kind: str, ref_id: str) -> None:
        with self.conn:
            self._delete_ref(project_id, ref_kind, ref_id)

    def delete_project(self, project_id: str) -> None:
        with self.conn:
            self._delete_rows(
                "SELECT rowid AS rid FROM brain_index WHERE project_id = ?",
                (project_id,),
            )

    def delete_document_sections(self, document_id: str) -> None:
        with self.conn:
            self._delete_rows(
                "SELECT rowid AS rid FROM brain_index"
                " WHERE ref_kind = 'section' AND ref_id IN"
                " (SELECT id FROM sections WHERE document_id = ?)",
                (document_id,),
            )

    def search(
        self, project_id: str, query: str, limit: int = 10
    ) -> list[sqlite3.Row]:
        match = build_match_query(query)
        if match is None:
            return []
        return self.conn.execute(
            "SELECT ref_kind, ref_id,"
            " snippet(brain_index, 3, '«', '»', '…', 12) AS snippet,"
            " bm25(brain_index) AS score"
            " FROM brain_index"
            " WHERE brain_index MATCH ? AND project_id = ?"
            " ORDER BY score LIMIT ?",
            (match, project_id, max(0, limit)),
        ).fetchall()

    def count(self, project_id: str | None = None) -> int:
        if project_id is None:
            row = self.conn.execute("SELECT COUNT(*) FROM brain_index").fetchone()
        else:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM brain_index WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return int(row[0])

    def _delete_ref(self, project_id: str, ref_kind: str, ref_id: str) -> None:
        self._delete_rows(
            "SELECT rowid AS rid FROM brain_index"
            " WHERE project_id = ? AND ref_kind = ? AND ref_id = ?",
            (project_id, ref_kind, ref_id),
        )

    def _delete_rows(self, query: str, params: tuple[object, ...]) -> None:
        rowids = [row["rid"] for row in self.conn.execute(query, params).fetchall()]
        for rowid in rowids:
            self.conn.execute("DELETE FROM brain_index WHERE rowid = ?", (rowid,))
