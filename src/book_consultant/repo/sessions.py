"""Repository delle sessioni di chat: solo i riassunti per il contesto."""

from __future__ import annotations

import sqlite3


class SessionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def summaries(self, project_id: str, limit: int = 3) -> list[dict[str, str]]:
        rows = self.conn.execute(
            "SELECT id, title, last_agent, summary, started_at FROM sessions"
            " WHERE project_id = ? AND summary != ''"
            " ORDER BY started_at DESC LIMIT ?",
            (project_id, max(0, limit)),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "agent": row["last_agent"],
                "summary": row["summary"],
                "started_at": row["started_at"],
            }
            for row in rows
        ]
