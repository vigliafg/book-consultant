"""Operazioni atomiche sull'intero contenuto di un documento.

Servono al versioning: lettura per lo snapshot e sostituzione integrale per
il restore. Restano nell'unico strato che parla SQL con il database.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..db.schema import now_iso
from ..models import Block, Document, Section
from .errors import NotFound, ValidationError


@dataclass(frozen=True)
class UpdateResult:
    written: int
    skipped: list[str]


class DocumentContentRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def load(
        self, document_id: str
    ) -> tuple[Document, list[Section], list[Block]]:
        row = self.conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"Documento non trovato: {document_id}")
        document = Document.from_row(row)
        sections = [
            Section.from_row(item)
            for item in self.conn.execute(
                "SELECT * FROM sections WHERE document_id = ? AND deleted = 0"
                " ORDER BY COALESCE(parent_id, ''), order_index, id",
                (document_id,),
            ).fetchall()
        ]
        blocks = [
            Block.from_row(item)
            for item in self.conn.execute(
                "SELECT * FROM blocks WHERE document_id = ? AND deleted = 0"
                " ORDER BY section_id, order_index, id",
                (document_id,),
            ).fetchall()
        ]
        return document, sections, blocks

    def apply_block_updates(
        self,
        document_id: str,
        updates: Mapping[str, tuple[str | None, dict[str, object] | None]],
        *,
        now: str | None = None,
    ) -> UpdateResult:
        """Scrive in una sola transazione i blocchi modificati in memoria.

        `updates` mappa `block_id -> (testo, attrs)`; `None` lascia il campo
        invariato. I blocchi mancanti o cancellati finiscono in `skipped`.
        """
        stamp = now or now_iso()
        written = 0
        skipped: list[str] = []
        with self.conn:
            for block_id, (text, attrs) in updates.items():
                if text is not None and attrs is not None:
                    cursor = self.conn.execute(
                        "UPDATE blocks SET text = ?, attrs_json = ?, updated_at = ?"
                        " WHERE id = ? AND document_id = ? AND deleted = 0",
                        (text, json.dumps(attrs), stamp, block_id, document_id),
                    )
                elif text is not None:
                    cursor = self.conn.execute(
                        "UPDATE blocks SET text = ?, updated_at = ?"
                        " WHERE id = ? AND document_id = ? AND deleted = 0",
                        (text, stamp, block_id, document_id),
                    )
                elif attrs is not None:
                    cursor = self.conn.execute(
                        "UPDATE blocks SET attrs_json = ?, updated_at = ?"
                        " WHERE id = ? AND document_id = ? AND deleted = 0",
                        (json.dumps(attrs), stamp, block_id, document_id),
                    )
                else:
                    continue
                if cursor.rowcount > 0:
                    written += 1
                else:
                    skipped.append(block_id)
            if written:
                self.conn.execute(
                    "UPDATE documents SET rev_counter = rev_counter + 1 WHERE id = ?",
                    (document_id,),
                )
        return UpdateResult(written=written, skipped=skipped)

    def replace(
        self,
        document_id: str,
        *,
        title: str,
        metadata: dict[str, object],
        sections: Sequence[Section],
        blocks: Sequence[Block],
        now: str | None = None,
    ) -> None:
        """Sostituisce il contenuto del documento con quello dello snapshot."""
        stamp = now or now_iso()
        section_ids = {section.id for section in sections}
        if len(section_ids) != len(sections):
            raise ValidationError("Snapshot con sezioni duplicate")
        for section in sections:
            if section.parent_id is not None and section.parent_id not in section_ids:
                raise ValidationError("Snapshot con sezione padre mancante")
            if section.parent_id == section.id:
                raise ValidationError("Snapshot con sezione figlia di se stessa")
        for block in blocks:
            if block.section_id not in section_ids:
                raise ValidationError("Snapshot con blocco orfano")
        if len({block.id for block in blocks}) != len(blocks):
            raise ValidationError("Snapshot con blocchi duplicati")

        with self.conn:
            cursor = self.conn.execute(
                "UPDATE documents SET title = ?, metadata_json = ?,"
                " rev_counter = rev_counter + 1 WHERE id = ?",
                (title, json.dumps(metadata), document_id),
            )
            if cursor.rowcount == 0:
                raise NotFound(f"Documento non trovato: {document_id}")
            self.conn.execute(
                "DELETE FROM blocks WHERE document_id = ?", (document_id,)
            )
            self.conn.execute(
                "DELETE FROM sections WHERE document_id = ?", (document_id,)
            )
            for section in sections:
                self.conn.execute(
                    "INSERT INTO sections"
                    " (id, document_id, parent_id, order_index, title,"
                    "  collapsed, bookmarked, deleted, updated_at)"
                    " VALUES (?, ?, NULL, ?, ?, ?, ?, 0, ?)",
                    (
                        section.id,
                        document_id,
                        section.order_index,
                        section.title,
                        int(section.collapsed),
                        int(section.bookmarked),
                        section.updated_at or stamp,
                    ),
                )
            for section in sections:
                if section.parent_id is not None:
                    self.conn.execute(
                        "UPDATE sections SET parent_id = ? WHERE id = ?",
                        (section.parent_id, section.id),
                    )
            for block in blocks:
                self.conn.execute(
                    "INSERT INTO blocks"
                    " (id, document_id, section_id, order_index, type, text,"
                    "  attrs_json, deleted, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
                    (
                        block.id,
                        document_id,
                        block.section_id,
                        block.order_index,
                        block.type,
                        block.text,
                        json.dumps(block.attrs),
                        block.updated_at or stamp,
                    ),
                )
