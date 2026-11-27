"""Repository dei progetti."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.schema import now_iso
from ..models import Project
from .errors import NotFound, ValidationError
from .ids import new_id


class ProjectRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(
        self,
        name: str,
        author: str = "",
        settings: dict[str, Any] | None = None,
        project_id: str | None = None,
    ) -> Project:
        name = name.strip()
        if not name:
            raise ValidationError("Il nome del progetto è obbligatorio")
        now = now_iso()
        pid = project_id or new_id("project")
        with self.conn:
            self.conn.execute(
                "INSERT INTO projects (id, name, author, created_at, updated_at, settings_json)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (pid, name, author.strip(), now, now, json.dumps(settings or {})),
            )
        return self.require(pid)

    def get(self, project_id: str) -> Project | None:
        row = self.conn.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        return Project.from_row(row) if row else None

    def require(self, project_id: str) -> Project:
        project = self.get(project_id)
        if project is None:
            raise NotFound(f"Progetto non trovato: {project_id}")
        return project

    def list(self) -> list[Project]:
        rows = self.conn.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC, created_at DESC"
        ).fetchall()
        return [Project.from_row(row) for row in rows]

    def update(
        self,
        project_id: str,
        *,
        name: str | None = None,
        author: str | None = None,
        settings: dict[str, Any] | None = None,
    ) -> Project:
        current = self.require(project_id)
        new_name = current.name if name is None else name.strip()
        if not new_name:
            raise ValidationError("Il nome del progetto è obbligatorio")
        new_author = current.author if author is None else author.strip()
        new_settings = current.settings if settings is None else settings
        with self.conn:
            self.conn.execute(
                "UPDATE projects SET name = ?, author = ?, settings_json = ?, updated_at = ?"
                " WHERE id = ?",
                (
                    new_name,
                    new_author,
                    json.dumps(new_settings),
                    now_iso(),
                    project_id,
                ),
            )
        return self.require(project_id)

    def delete(self, project_id: str) -> bool:
        with self.conn:
            cursor = self.conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        return cursor.rowcount > 0

    def touch(self, project_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now_iso(), project_id),
            )
