"""Repository delle sessioni di chat e dei messaggi."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.schema import now_iso_us
from ..models import Message, Session
from .errors import NotFound, ValidationError
from .ids import new_id

ROLES = frozenset({"system", "user", "assistant", "tool"})
NEW_SESSION_TITLE = "Nuova conversazione"

_SESSION_COLUMNS = (
    "id, project_id, title, started_at, ended_at, summary, last_agent"
)
_MESSAGE_COLUMNS = (
    "id, session_id, role, agent, content, meta_json, created_at"
)


class SessionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- sessioni -------------------------------------------------------

    def get(self, session_id: str) -> Session | None:
        row = self.conn.execute(
            f"SELECT {_SESSION_COLUMNS} FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return Session.from_row(row) if row else None

    def require(self, session_id: str) -> Session:
        session = self.get(session_id)
        if session is None:
            raise NotFound(f"Sessione non trovata: {session_id}")
        return session

    def create(
        self,
        project_id: str,
        title: str = NEW_SESSION_TITLE,
        *,
        agent: str = "",
        session_id: str | None = None,
        started_at: str | None = None,
    ) -> Session:
        if self.conn.execute(
            "SELECT 1 FROM projects WHERE id = ?", (project_id,)
        ).fetchone() is None:
            raise NotFound(f"Progetto non trovato: {project_id}")
        sid = session_id or new_id("session")
        with self.conn:
            self.conn.execute(
                "INSERT INTO sessions"
                " (id, project_id, title, started_at, summary, last_agent)"
                " VALUES (?, ?, ?, ?, '', ?)",
                (
                    sid,
                    project_id,
                    title.strip() or NEW_SESSION_TITLE,
                    started_at or now_iso_us(),
                    agent,
                ),
            )
        return self.require(sid)

    def list_for_project(
        self, project_id: str, limit: int = 20
    ) -> list[Session]:
        rows = self.conn.execute(
            f"SELECT {_SESSION_COLUMNS} FROM sessions"
            " WHERE project_id = ?"
            " ORDER BY started_at DESC, rowid DESC LIMIT ?",
            (project_id, max(0, limit)),
        ).fetchall()
        return [Session.from_row(row) for row in rows]

    def end(
        self,
        session_id: str,
        *,
        summary: str | None = None,
        agent: str | None = None,
        ended_at: str | None = None,
    ) -> Session:
        self.require(session_id)
        sets = ["ended_at = ?"]
        values: list[Any] = [ended_at or now_iso_us()]
        if summary is not None:
            sets.append("summary = ?")
            values.append(summary.strip())
        if agent is not None:
            sets.append("last_agent = ?")
            values.append(agent)
        values.append(session_id)
        with self.conn:
            self.conn.execute(
                f"UPDATE sessions SET {', '.join(sets)} WHERE id = ?", values
            )
        return self.require(session_id)

    def update_summary(
        self, session_id: str, summary: str, *, agent: str | None = None
    ) -> Session:
        """Aggiorna il riassunto senza chiudere la sessione."""
        self.require(session_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sessions SET summary = ? WHERE id = ?",
                (summary.strip(), session_id),
            )
            if agent is not None:
                self.conn.execute(
                    "UPDATE sessions SET last_agent = ? WHERE id = ?",
                    (agent, session_id),
                )
        return self.require(session_id)

    def update_title(self, session_id: str, title: str) -> Session:
        cleaned = title.strip() or NEW_SESSION_TITLE
        self.require(session_id)
        with self.conn:
            self.conn.execute(
                "UPDATE sessions SET title = ? WHERE id = ?",
                (cleaned, session_id),
            )
        return self.require(session_id)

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

    # --- messaggi -------------------------------------------------------

    def append(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        agent: str | None = None,
        meta: dict[str, Any] | None = None,
        message_id: str | None = None,
        created_at: str | None = None,
    ) -> Message:
        if role not in ROLES:
            raise ValidationError(f"Ruolo del messaggio non valido: {role}")
        if not content.strip():
            raise ValidationError("Il messaggio è vuoto")
        self.require(session_id)
        mid = message_id or new_id("message")
        with self.conn:
            self.conn.execute(
                "INSERT INTO messages"
                " (id, session_id, role, agent, content, meta_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    mid,
                    session_id,
                    role,
                    agent,
                    content,
                    json.dumps(meta or {}, ensure_ascii=False),
                    created_at or now_iso_us(),
                ),
            )
            if agent:
                self.conn.execute(
                    "UPDATE sessions SET last_agent = ? WHERE id = ?",
                    (agent, session_id),
                )
        return self.require_message(mid)

    def get_message(self, message_id: str) -> Message | None:
        row = self.conn.execute(
            f"SELECT {_MESSAGE_COLUMNS} FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        return Message.from_row(row) if row else None

    def require_message(self, message_id: str) -> Message:
        message = self.get_message(message_id)
        if message is None:
            raise NotFound(f"Messaggio non trovato: {message_id}")
        return message

    def update_message_meta(
        self, message_id: str, meta: dict[str, Any]
    ) -> Message:
        self.require_message(message_id)
        with self.conn:
            self.conn.execute(
                "UPDATE messages SET meta_json = ? WHERE id = ?",
                (json.dumps(meta, ensure_ascii=False), message_id),
            )
        return self.require_message(message_id)

    def messages(self, session_id: str, limit: int = 50) -> list[Message]:
        """Ultimi ``limit`` messaggi, in ordine cronologico."""
        rows = self.conn.execute(
            f"SELECT {_MESSAGE_COLUMNS} FROM messages"
            " WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
            (session_id,),
        ).fetchall()
        if limit > 0:
            rows = rows[-limit:]
        return [Message.from_row(row) for row in rows]

    def message_count(self, session_id: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone()
        return int(row[0])
