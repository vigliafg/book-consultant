"""Repository dei documenti."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..models import Document
from .errors import NotFound, ValidationError
from .ids import new_id


class DocumentRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(
        self,
        project_id: str,
        title: str,
        metadata: dict[str, Any] | None = None,
        document_id: str | None = None,
    ) -> Document:
        title = title.strip()
        if not title:
            raise ValidationError("Il titolo del documento è obbligatorio")
        did = document_id or new_id("document")
        with self.conn:
            self.conn.execute(
                "INSERT INTO documents (id, project_id, title, metadata_json)"
                " VALUES (?, ?, ?, ?)",
                (did, project_id, title, json.dumps(metadata or {})),
            )
        return self.require(did)

    def get(self, document_id: str) -> Document | None:
        row = self.conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        return Document.from_row(row) if row else None

    def require(self, document_id: str) -> Document:
        document = self.get(document_id)
        if document is None:
            raise NotFound(f"Documento non trovato: {document_id}")
        return document

    def list_for_project(self, project_id: str) -> list[Document]:
        rows = self.conn.execute(
            "SELECT * FROM documents WHERE project_id = ? ORDER BY title", (project_id,)
        ).fetchall()
        return [Document.from_row(row) for row in rows]

    def primary_for_project(self, project_id: str) -> Document | None:
        row = self.conn.execute(
            "SELECT * FROM documents WHERE project_id = ? ORDER BY title LIMIT 1",
            (project_id,),
        ).fetchone()
        return Document.from_row(row) if row else None

    def update_title(self, document_id: str, title: str) -> Document:
        self.require(document_id)
        title = title.strip()
        if not title:
            raise ValidationError("Il titolo del documento è obbligatorio")
        with self.conn:
            self.conn.execute(
                "UPDATE documents SET title = ? WHERE id = ?", (title, document_id)
            )
        return self.require(document_id)

    def bump_revision(self, document_id: str) -> int:
        self.require(document_id)
        with self.conn:
            self.conn.execute(
                "UPDATE documents SET rev_counter = rev_counter + 1 WHERE id = ?",
                (document_id,),
            )
        return self.require(document_id).rev_counter

    def delete(self, document_id: str) -> bool:
        with self.conn:
            cursor = self.conn.execute(
                "DELETE FROM documents WHERE id = ?", (document_id,)
            )
        return cursor.rowcount > 0
