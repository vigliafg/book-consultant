"""Repository delle fonti importate o create dalla ricerca."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.schema import now_iso
from ..models import Source
from .errors import NotFound, ValidationError
from .ids import new_id


class SourceRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, source_id: str) -> Source | None:
        row = self.conn.execute(
            "SELECT * FROM sources WHERE id = ?", (source_id,)
        ).fetchone()
        return Source.from_row(row) if row else None

    def require(self, source_id: str) -> Source:
        source = self.get(source_id)
        if source is None:
            raise NotFound(f"Fonte non trovata: {source_id}")
        return source

    def list_for_project(self, project_id: str) -> list[Source]:
        rows = self.conn.execute(
            "SELECT * FROM sources WHERE project_id = ? ORDER BY created_at DESC, id",
            (project_id,),
        ).fetchall()
        return [Source.from_row(row) for row in rows]

    def create(
        self,
        project_id: str,
        kind: str,
        title: str,
        *,
        origin_path: str | None = None,
        stored_path: str | None = None,
        sha256: str | None = None,
        mime: str = "",
        status: str = "ready",
        extracted_text: str | None = None,
        metadata: dict[str, Any] | None = None,
        source_id: str | None = None,
    ) -> Source:
        title = title.strip()
        if not title:
            raise ValidationError("Il titolo della fonte è obbligatorio")
        now = now_iso()
        sid = source_id or new_id("source")
        with self.conn:
            self.conn.execute(
                "INSERT INTO sources"
                " (id, project_id, kind, title, origin_path, stored_path, sha256,"
                "  mime, status, extracted_text, metadata_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid,
                    project_id,
                    kind,
                    title,
                    origin_path,
                    stored_path,
                    sha256,
                    mime,
                    status,
                    extracted_text,
                    json.dumps(metadata or {}),
                    now,
                    now,
                ),
            )
        return self.require(sid)

    def set_extracted_text(
        self, source_id: str, text: str | None, *, status: str = "ready"
    ) -> Source:
        self.require(source_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sources SET extracted_text = ?, status = ?, updated_at = ?"
                " WHERE id = ?",
                (text, status, now_iso(), source_id),
            )
        return self.require(source_id)
