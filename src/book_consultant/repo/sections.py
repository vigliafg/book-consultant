"""Repository delle sezioni."""

from __future__ import annotations

import sqlite3

from ..db.schema import now_iso
from ..models import Section
from .errors import NotFound, ValidationError
from .ids import new_id


class SectionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- lettura --------------------------------------------------------

    def get(self, section_id: str, *, include_deleted: bool = False) -> Section | None:
        query = "SELECT * FROM sections WHERE id = ?"
        if not include_deleted:
            query += " AND deleted = 0"
        row = self.conn.execute(query, (section_id,)).fetchone()
        return Section.from_row(row) if row else None

    def require(self, section_id: str, *, include_deleted: bool = False) -> Section:
        section = self.get(section_id, include_deleted=include_deleted)
        if section is None:
            raise NotFound(f"Sezione non trovata: {section_id}")
        return section

    def list_for_document(self, document_id: str) -> list[Section]:
        rows = self.conn.execute(
            "SELECT * FROM sections WHERE document_id = ? AND deleted = 0"
            " ORDER BY COALESCE(parent_id, ''), order_index, title",
            (document_id,),
        ).fetchall()
        return [Section.from_row(row) for row in rows]

    def children(
        self, document_id: str, parent_id: str | None = None
    ) -> list[Section]:
        rows = self.conn.execute(
            "SELECT * FROM sections WHERE document_id = ? AND deleted = 0"
            " AND parent_id IS ? ORDER BY order_index",
            (document_id, parent_id),
        ).fetchall()
        return [Section.from_row(row) for row in rows]

    def count_for_document(self, document_id: str) -> int:
        return int(
            self.conn.execute(
                "SELECT COUNT(*) FROM sections WHERE document_id = ? AND deleted = 0",
                (document_id,),
            ).fetchone()[0]
        )

    # --- scrittura ------------------------------------------------------

    def create(
        self,
        document_id: str,
        title: str = "",
        parent_id: str | None = None,
        order_index: int | None = None,
        section_id: str | None = None,
    ) -> Section:
        self._require_document(document_id)
        if parent_id is not None:
            parent = self.require(parent_id)
            if parent.document_id != document_id:
                raise ValidationError("La sezione padre appartiene a un altro documento")
        position = (
            self._next_order(document_id, parent_id)
            if order_index is None
            else max(0, order_index)
        )
        sid = section_id or new_id("section")
        with self.conn:
            self.conn.execute(
                "INSERT INTO sections"
                " (id, document_id, parent_id, order_index, title, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (sid, document_id, parent_id, position, title.strip(), now_iso()),
            )
            self._normalize(document_id, parent_id)
        return self.require(sid)

    def update_title(self, section_id: str, title: str) -> Section:
        self.require(section_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sections SET title = ?, updated_at = ? WHERE id = ?",
                (title.strip(), now_iso(), section_id),
            )
        return self.require(section_id)

    def set_collapsed(self, section_id: str, collapsed: bool) -> Section:
        self.require(section_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sections SET collapsed = ?, updated_at = ? WHERE id = ?",
                (int(collapsed), now_iso(), section_id),
            )
        return self.require(section_id)

    def set_bookmarked(self, section_id: str, bookmarked: bool) -> Section:
        self.require(section_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sections SET bookmarked = ?, updated_at = ? WHERE id = ?",
                (int(bookmarked), now_iso(), section_id),
            )
        return self.require(section_id)

    def set_collapsed_for_document(self, document_id: str, collapsed: bool) -> int:
        """Collassa o espande tutte le sezioni del documento in una transazione."""
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE sections SET collapsed = ?, updated_at = ?"
                " WHERE document_id = ? AND deleted = 0 AND collapsed != ?",
                (int(collapsed), now_iso(), document_id, int(collapsed)),
            )
        return max(0, cursor.rowcount)

    def move(
        self, section_id: str, parent_id: str | None, position: int
    ) -> Section:
        section = self.require(section_id)
        if parent_id is not None:
            parent = self.require(parent_id)
            if parent.document_id != section.document_id:
                raise ValidationError("La sezione padre appartiene a un altro documento")
            if parent_id == section_id:
                raise ValidationError("Una sezione non può essere figlia di se stessa")
            if self._is_descendant(section_id, parent_id):
                raise ValidationError(
                    "Una sezione non può essere spostata dentro la propria discendenza"
                )
        old_parent = section.parent_id
        with self.conn:
            self.conn.execute(
                "UPDATE sections SET parent_id = ?, updated_at = ? WHERE id = ?",
                (parent_id, now_iso(), section_id),
            )
            self._place(section.document_id, parent_id, section_id, position)
            if old_parent != parent_id:
                self._normalize(section.document_id, old_parent)
        return self.require(section_id)

    def soft_delete(self, section_id: str) -> None:
        self.require(section_id)
        now = now_iso()
        with self.conn:
            self.conn.execute(
                """
                WITH RECURSIVE subtree(id) AS (
                    SELECT id FROM sections WHERE id = ?
                    UNION ALL
                    SELECT s.id FROM sections s JOIN subtree t ON s.parent_id = t.id
                )
                UPDATE sections SET deleted = 1, updated_at = ?
                WHERE id IN (SELECT id FROM subtree)
                """,
                (section_id, now),
            )
            self.conn.execute(
                """
                WITH RECURSIVE subtree(id) AS (
                    SELECT id FROM sections WHERE id = ?
                    UNION ALL
                    SELECT s.id FROM sections s JOIN subtree t ON s.parent_id = t.id
                )
                UPDATE blocks SET deleted = 1, updated_at = ?
                WHERE section_id IN (SELECT id FROM subtree)
                """,
                (section_id, now),
            )
            deleted = self.get(section_id, include_deleted=True)
            if deleted is not None:
                self._normalize(deleted.document_id, deleted.parent_id)

    # --- helper ---------------------------------------------------------

    def _is_descendant(self, ancestor_id: str, candidate_id: str) -> bool:
        row = self.conn.execute(
            """
            WITH RECURSIVE subtree(id) AS (
                SELECT id FROM sections WHERE id = ?
                UNION ALL
                SELECT s.id FROM sections s JOIN subtree t ON s.parent_id = t.id
            )
            SELECT 1 FROM subtree WHERE id = ? LIMIT 1
            """,
            (ancestor_id, candidate_id),
        ).fetchone()
        return row is not None

    def _require_document(self, document_id: str) -> None:
        exists = self.conn.execute(
            "SELECT 1 FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if not exists:
            raise NotFound(f"Documento non trovato: {document_id}")

    def _next_order(self, document_id: str, parent_id: str | None) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(MAX(order_index), -1) + 1 FROM sections"
            " WHERE document_id = ? AND parent_id IS ? AND deleted = 0",
            (document_id, parent_id),
        ).fetchone()
        return int(row[0])

    def _normalize(self, document_id: str, parent_id: str | None) -> None:
        rows = self.conn.execute(
            "SELECT id FROM sections WHERE document_id = ? AND parent_id IS ?"
            " AND deleted = 0 ORDER BY order_index, title, id",
            (document_id, parent_id),
        ).fetchall()
        for index, row in enumerate(rows):
            self.conn.execute(
                "UPDATE sections SET order_index = ? WHERE id = ?",
                (index, row["id"]),
            )

    def _place(
        self, document_id: str, parent_id: str | None, section_id: str, position: int
    ) -> None:
        rows = [
            row["id"]
            for row in self.conn.execute(
                "SELECT id FROM sections WHERE document_id = ? AND parent_id IS ?"
                " AND deleted = 0 AND id != ? ORDER BY order_index, title, id",
                (document_id, parent_id, section_id),
            ).fetchall()
        ]
        index = max(0, min(position, len(rows)))
        rows.insert(index, section_id)
        for order_index, sid in enumerate(rows):
            self.conn.execute(
                "UPDATE sections SET order_index = ? WHERE id = ?",
                (order_index, sid),
            )
