"""Repository delle revisioni: snapshot compressi del documento."""

from __future__ import annotations

import sqlite3

from ..db.schema import now_iso_us
from ..models import SNAPSHOT_VERSION, Revision
from .errors import NotFound, ValidationError
from .ids import new_id

KINDS = frozenset({"autosave", "checkpoint", "restore", "import", "export"})

_COLUMNS = (
    "id, document_id, created_at, actor, kind, base_revision_id,"
    " schema_version, summary, length(snapshot) AS size_bytes"
)


class RevisionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- lettura --------------------------------------------------------

    def get(self, revision_id: str) -> Revision | None:
        row = self.conn.execute(
            f"SELECT {_COLUMNS} FROM revisions WHERE id = ?", (revision_id,)
        ).fetchone()
        return Revision.from_row(row) if row else None

    def require(self, revision_id: str) -> Revision:
        revision = self.get(revision_id)
        if revision is None:
            raise NotFound(f"Revisione non trovata: {revision_id}")
        return revision

    def load_snapshot(self, revision_id: str) -> bytes:
        row = self.conn.execute(
            "SELECT snapshot FROM revisions WHERE id = ?", (revision_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"Revisione non trovata: {revision_id}")
        return bytes(row["snapshot"])

    def list_for_document(self, document_id: str, limit: int = 50) -> list[Revision]:
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM revisions WHERE document_id = ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (document_id, max(0, limit)),
        ).fetchall()
        return [Revision.from_row(row) for row in rows]

    def list_all(self, document_id: str | None = None) -> list[Revision]:
        if document_id is None:
            rows = self.conn.execute(
                f"SELECT {_COLUMNS} FROM revisions ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        else:
            rows = self.conn.execute(
                f"SELECT {_COLUMNS} FROM revisions WHERE document_id = ?"
                " ORDER BY created_at DESC, rowid DESC",
                (document_id,),
            ).fetchall()
        return [Revision.from_row(row) for row in rows]

    def latest(
        self, document_id: str, *, kind: str | None = None
    ) -> Revision | None:
        if kind is None:
            row = self.conn.execute(
                f"SELECT {_COLUMNS} FROM revisions WHERE document_id = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (document_id,),
            ).fetchone()
        else:
            row = self.conn.execute(
                f"SELECT {_COLUMNS} FROM revisions WHERE document_id = ? AND kind = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (document_id, kind),
            ).fetchone()
        return Revision.from_row(row) if row else None

    def previous(self, revision: Revision) -> Revision | None:
        """La revisione immediatamente precedente nello stesso documento."""
        row = self.conn.execute(
            f"SELECT {_COLUMNS} FROM revisions"
            " WHERE document_id = ? AND (created_at < ? OR (created_at = ? AND rowid < ?))"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (
                revision.document_id,
                revision.created_at,
                revision.created_at,
                self._rowid(revision.id),
            ),
        ).fetchone()
        return Revision.from_row(row) if row else None

    def count(self, document_id: str | None = None) -> int:
        if document_id is None:
            row = self.conn.execute("SELECT COUNT(*) FROM revisions").fetchone()
        else:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM revisions WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        return int(row[0])

    def total_bytes(self, document_id: str | None = None) -> int:
        if document_id is None:
            row = self.conn.execute(
                "SELECT COALESCE(SUM(length(snapshot)), 0) FROM revisions"
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT COALESCE(SUM(length(snapshot)), 0) FROM revisions"
                " WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        return int(row[0])

    # --- scrittura ------------------------------------------------------

    def create(
        self,
        document_id: str,
        snapshot: bytes,
        *,
        actor: str = "user",
        kind: str = "autosave",
        summary: str = "",
        base_revision_id: str | None = None,
        schema_version: int = SNAPSHOT_VERSION,
        revision_id: str | None = None,
        created_at: str | None = None,
    ) -> Revision:
        if kind not in KINDS:
            raise ValidationError(f"Tipo di revisione non valido: {kind}")
        if not snapshot:
            raise ValidationError("Lo snapshot della revisione è vuoto")
        exists = self.conn.execute(
            "SELECT 1 FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if exists is None:
            raise NotFound(f"Documento non trovato: {document_id}")
        rid = revision_id or new_id("revision")
        with self.conn:
            self.conn.execute(
                "INSERT INTO revisions"
                " (id, document_id, created_at, actor, kind, base_revision_id,"
                "  schema_version, snapshot, summary)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    rid,
                    document_id,
                    created_at or now_iso_us(),
                    actor,
                    kind,
                    base_revision_id,
                    schema_version,
                    snapshot,
                    summary,
                ),
            )
        return self.require(rid)

    def delete(self, revision_id: str) -> bool:
        with self.conn:
            cursor = self.conn.execute(
                "DELETE FROM revisions WHERE id = ?", (revision_id,)
            )
        return cursor.rowcount > 0

    # --- helper ---------------------------------------------------------

    def _rowid(self, revision_id: str) -> int:
        row = self.conn.execute(
            "SELECT rowid FROM revisions WHERE id = ?", (revision_id,)
        ).fetchone()
        return int(row[0]) if row else 0
