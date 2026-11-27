"""Repository dei blocchi."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.schema import now_iso
from ..models import Block
from .errors import NotFound, ValidationError
from .ids import new_id

BLOCK_TYPES = frozenset(
    {"paragraph", "heading", "quote", "list", "table", "image", "diagram", "code"}
)


class BlockRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, block_id: str, *, include_deleted: bool = False) -> Block | None:
        query = "SELECT * FROM blocks WHERE id = ?"
        if not include_deleted:
            query += " AND deleted = 0"
        row = self.conn.execute(query, (block_id,)).fetchone()
        return Block.from_row(row) if row else None

    def require(self, block_id: str, *, include_deleted: bool = False) -> Block:
        block = self.get(block_id, include_deleted=include_deleted)
        if block is None:
            raise NotFound(f"Blocco non trovato: {block_id}")
        return block

    def list_for_section(self, section_id: str) -> list[Block]:
        rows = self.conn.execute(
            "SELECT * FROM blocks WHERE section_id = ? AND deleted = 0"
            " ORDER BY order_index, id",
            (section_id,),
        ).fetchall()
        return [Block.from_row(row) for row in rows]

    def count_for_section(self, section_id: str) -> int:
        return int(
            self.conn.execute(
                "SELECT COUNT(*) FROM blocks WHERE section_id = ? AND deleted = 0",
                (section_id,),
            ).fetchone()[0]
        )

    def list_for_document(self, document_id: str) -> list[Block]:
        rows = self.conn.execute(
            "SELECT * FROM blocks WHERE document_id = ? AND deleted = 0"
            " ORDER BY section_id, order_index, id",
            (document_id,),
        ).fetchall()
        return [Block.from_row(row) for row in rows]

    def count_by_section(self, document_id: str) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT section_id, COUNT(*) AS total FROM blocks"
            " WHERE document_id = ? AND deleted = 0 GROUP BY section_id",
            (document_id,),
        ).fetchall()
        return {row["section_id"]: int(row["total"]) for row in rows}

    def create(
        self,
        document_id: str,
        section_id: str,
        type: str,
        text: str = "",
        attrs: dict[str, Any] | None = None,
        order_index: int | None = None,
        block_id: str | None = None,
    ) -> Block:
        if type not in BLOCK_TYPES:
            raise ValidationError(f"Tipo di blocco non valido: {type}")
        section = self.conn.execute(
            "SELECT document_id FROM sections WHERE id = ? AND deleted = 0",
            (section_id,),
        ).fetchone()
        if section is None:
            raise NotFound(f"Sezione non trovata: {section_id}")
        if section["document_id"] != document_id:
            raise ValidationError("La sezione appartiene a un altro documento")

        position = (
            self._next_order(section_id) if order_index is None else max(0, order_index)
        )
        bid = block_id or new_id("block")
        with self.conn:
            self.conn.execute(
                "INSERT INTO blocks"
                " (id, document_id, section_id, order_index, type, text, attrs_json, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    bid,
                    document_id,
                    section_id,
                    position,
                    type,
                    text,
                    json.dumps(attrs or {}),
                    now_iso(),
                ),
            )
            self._normalize(section_id)
        return self.require(bid)

    def update_text(self, block_id: str, text: str) -> Block:
        self.require(block_id)
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET text = ?, updated_at = ? WHERE id = ?",
                (text, now_iso(), block_id),
            )
        return self.require(block_id)

    def update_attrs(self, block_id: str, attrs: dict[str, Any]) -> Block:
        self.require(block_id)
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET attrs_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(attrs), now_iso(), block_id),
            )
        return self.require(block_id)

    def update(
        self,
        block_id: str,
        *,
        text: str | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> Block:
        current = self.require(block_id)
        new_text = current.text if text is None else text
        new_attrs = current.attrs if attrs is None else attrs
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET text = ?, attrs_json = ?, updated_at = ? WHERE id = ?",
                (new_text, json.dumps(new_attrs), now_iso(), block_id),
            )
        return self.require(block_id)

    def update_content(
        self,
        block_id: str,
        *,
        type: str | None = None,
        text: str | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> Block:
        """Sostituisce tipo, testo e attributi in un solo aggiornamento."""
        current = self.require(block_id)
        new_type = current.type if type is None else type
        if new_type not in BLOCK_TYPES:
            raise ValidationError(f"Tipo di blocco non valido: {new_type}")
        new_text = current.text if text is None else text
        new_attrs = current.attrs if attrs is None else attrs
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET type = ?, text = ?, attrs_json = ?,"
                " updated_at = ? WHERE id = ?",
                (
                    new_type,
                    new_text,
                    json.dumps(new_attrs),
                    now_iso(),
                    block_id,
                ),
            )
        return self.require(block_id)

    def soft_delete(self, block_id: str) -> None:
        block = self.require(block_id)
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET deleted = 1, updated_at = ? WHERE id = ?",
                (now_iso(), block_id),
            )
            self._normalize(block.section_id)

    def move(self, block_id: str, section_id: str, position: int) -> Block:
        block = self.require(block_id)
        target = self.conn.execute(
            "SELECT document_id FROM sections WHERE id = ? AND deleted = 0",
            (section_id,),
        ).fetchone()
        if target is None:
            raise NotFound(f"Sezione non trovata: {section_id}")
        if target["document_id"] != block.document_id:
            raise ValidationError("La sezione appartiene a un altro documento")

        old_section = block.section_id
        with self.conn:
            self.conn.execute(
                "UPDATE blocks SET section_id = ?, updated_at = ? WHERE id = ?",
                (section_id, now_iso(), block_id),
            )
            self._place(section_id, block_id, position)
            if old_section != section_id:
                self._normalize(old_section)
        return self.require(block_id)

    # --- helper ---------------------------------------------------------

    def _next_order(self, section_id: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(MAX(order_index), -1) + 1 FROM blocks"
            " WHERE section_id = ? AND deleted = 0",
            (section_id,),
        ).fetchone()
        return int(row[0])

    def _normalize(self, section_id: str) -> None:
        rows = self.conn.execute(
            "SELECT id FROM blocks WHERE section_id = ? AND deleted = 0"
            " ORDER BY order_index, id",
            (section_id,),
        ).fetchall()
        for index, row in enumerate(rows):
            self.conn.execute(
                "UPDATE blocks SET order_index = ? WHERE id = ?", (index, row["id"])
            )

    def _place(self, section_id: str, block_id: str, position: int) -> None:
        rows = [
            row["id"]
            for row in self.conn.execute(
                "SELECT id FROM blocks WHERE section_id = ? AND deleted = 0 AND id != ?"
                " ORDER BY order_index, id",
                (section_id, block_id),
            ).fetchall()
        ]
        index = max(0, min(position, len(rows)))
        rows.insert(index, block_id)
        for order_index, bid in enumerate(rows):
            self.conn.execute(
                "UPDATE blocks SET order_index = ? WHERE id = ?",
                (order_index, bid),
            )
