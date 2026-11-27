"""Versioning live: durevolezza, snapshot, checkpoint, restore, retention.

Due livelli distinti:

- **durevolezza**: il testo digitato resta in memoria e viene scritto in
  SQLite con un debounce di 1,5 s (`flush_due`). Un crash perde al massimo
  quella finestra;
- **cronologia**: una revisione `autosave` ogni 10 s al massimo, più
  `checkpoint` espliciti. Il restore crea sempre una revisione nuova.

Il servizio è sincrono e guidato da un clock iniettato: nessun thread. La UI
chiama `flush_due()` da un task asincrono periodico, `flush_all()` alla
chiusura e `checkpoint()` dopo import, proposte AI ed export.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
import time
import zlib
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .models import SNAPSHOT_VERSION, Block, Revision, Section
from .repo import Repositories, ValidationError
from .repo.content import UpdateResult
from .retention import RetentionPolicy, select_deletions


class SnapshotError(ValueError):
    """Snapshot illeggibile, corrotto o di una versione futura."""


@dataclass
class _Pending:
    text: str | None = None
    attrs: dict[str, Any] | None = None


@dataclass
class _Buffer:
    pending: dict[str, _Pending] = field(default_factory=dict)
    deadline: float | None = None
    last_revision_at: float | None = None


@dataclass(frozen=True)
class FlushResult:
    document_id: str
    written: int
    skipped: list[str]
    revision: Revision | None = None


@dataclass(frozen=True)
class RestoreResult:
    revision: Revision
    backup: Revision
    target: Revision


@dataclass(frozen=True)
class PruneResult:
    deleted: int
    bytes_freed: int
    remaining_bytes: int
    remaining: int


# --- snapshot ---------------------------------------------------------------


def encode_snapshot(state: dict[str, Any]) -> bytes:
    raw = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return zlib.compress(raw, 6)


def decode_snapshot(blob: bytes) -> dict[str, Any]:
    try:
        raw = zlib.decompress(blob)
    except zlib.error as error:
        raise SnapshotError("Snapshot compresso illeggibile") from error
    try:
        state = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SnapshotError("Snapshot non è JSON valido") from error
    if not isinstance(state, dict):
        raise SnapshotError("Snapshot non è un oggetto JSON")
    return upgrade_snapshot(state)


def upgrade_snapshot(state: dict[str, Any]) -> dict[str, Any]:
    """Porta uno snapshot alla versione corrente del formato."""
    version = state.get("snapshot_version")
    if not isinstance(version, int):
        raise SnapshotError("Snapshot senza numero di versione")
    if version < 1:
        raise SnapshotError(f"Versione snapshot non valida: {version}")
    if version > SNAPSHOT_VERSION:
        raise SnapshotError(
            f"Snapshot creato da una versione più recente ({version} > {SNAPSHOT_VERSION})"
        )
    if not isinstance(state.get("document"), dict):
        raise SnapshotError("Snapshot senza documento")
    if not isinstance(state.get("sections"), list):
        raise SnapshotError("Snapshot senza elenco sezioni")
    if not isinstance(state.get("blocks"), list):
        raise SnapshotError("Snapshot senza elenco blocchi")
    state["snapshot_version"] = SNAPSHOT_VERSION
    return state


def flatten_snapshot(state: dict[str, Any]) -> list[str]:
    """Testo lineare dello snapshot, per diff e ricerca rapida."""
    document = state.get("document", {})
    lines = [f"# {document.get('title', '')}"]
    children: dict[str | None, list[dict[str, Any]]] = defaultdict(list)
    for section in state.get("sections", []):
        children[section.get("parent_id")].append(section)
    for group in children.values():
        group.sort(key=lambda item: (item.get("order_index", 0), item.get("id", "")))
    blocks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for block in state.get("blocks", []):
        blocks[block.get("section_id", "")].append(block)
    for group in blocks.values():
        group.sort(key=lambda item: (item.get("order_index", 0), item.get("id", "")))

    def walk(parent_id: str | None, depth: int) -> None:
        for section in children.get(parent_id, []):
            lines.append(f"{'#' * min(depth + 2, 6)} {section.get('title', '')}")
            for block in blocks.get(section.get("id", ""), []):
                text = str(block.get("text", ""))
                if block.get("type") == "heading" and text:
                    lines.append(f"## {text}")
                elif text:
                    lines.extend(text.splitlines())
            walk(section.get("id"), depth + 1)

    walk(None, 0)
    return lines


# --- servizio ---------------------------------------------------------------


class VersioningService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] | None = None,
        flush_delay: float = 1.5,
        revision_interval: float = 10.0,
        retention: RetentionPolicy | None = None,
    ) -> None:
        self.conn = conn
        self.repos = Repositories.from_connection(conn)
        self.clock = clock
        self.wall_clock = wall_clock or (lambda: datetime.now(UTC))
        self.flush_delay = flush_delay
        self.revision_interval = revision_interval
        self.retention = retention or RetentionPolicy()
        self._buffers: dict[str, _Buffer] = {}

    # --- modifiche in memoria -------------------------------------------

    def stage_text(self, document_id: str, block_id: str, text: str) -> None:
        buffer = self._buffer(document_id)
        buffer.pending.setdefault(block_id, _Pending()).text = text
        buffer.deadline = self.clock() + self.flush_delay

    def stage_attrs(
        self, document_id: str, block_id: str, attrs: dict[str, Any]
    ) -> None:
        buffer = self._buffer(document_id)
        buffer.pending.setdefault(block_id, _Pending()).attrs = attrs
        buffer.deadline = self.clock() + self.flush_delay

    def has_pending(self, document_id: str) -> bool:
        buffer = self._buffers.get(document_id)
        return bool(buffer and buffer.pending)

    def pending_deadline(self, document_id: str) -> float | None:
        buffer = self._buffers.get(document_id)
        return buffer.deadline if buffer else None

    # --- durevolezza ----------------------------------------------------

    def flush(self, document_id: str) -> FlushResult:
        result = self._write_pending(document_id)
        if result is None:
            return FlushResult(document_id=document_id, written=0, skipped=[])

        revision = None
        buffer = self._buffer(document_id)
        now = self.clock()
        if result.written and (
            buffer.last_revision_at is None
            or now - buffer.last_revision_at >= self.revision_interval
        ):
            revision = self._create_revision(document_id, kind="autosave")
            buffer.last_revision_at = now
        return FlushResult(
            document_id=document_id,
            written=result.written,
            skipped=result.skipped,
            revision=revision,
        )

    def _write_pending(self, document_id: str) -> UpdateResult | None:
        """Scrive il buffer in SQLite senza creare revisioni."""
        buffer = self._buffers.get(document_id)
        if buffer is None or not buffer.pending:
            return None
        updates = {
            block_id: (pending.text, pending.attrs)
            for block_id, pending in buffer.pending.items()
        }
        result = self.repos.content.apply_block_updates(
            document_id, updates, now=self._stamp(seconds=True)
        )
        buffer.pending.clear()
        buffer.deadline = None
        return result

    def flush_due(self) -> list[FlushResult]:
        now = self.clock()
        due = [
            document_id
            for document_id, buffer in self._buffers.items()
            if buffer.pending and buffer.deadline is not None and now >= buffer.deadline
        ]
        return [self.flush(document_id) for document_id in due]

    def flush_all(self) -> list[FlushResult]:
        return [
            self.flush(document_id)
            for document_id, buffer in list(self._buffers.items())
            if buffer.pending
        ]

    # --- cronologia -----------------------------------------------------

    def checkpoint(
        self,
        document_id: str,
        *,
        actor: str = "user",
        kind: str = "checkpoint",
        summary: str = "",
    ) -> Revision:
        self._write_pending(document_id)
        revision = self._create_revision(
            document_id, actor=actor, kind=kind, summary=summary
        )
        self._buffer(document_id).last_revision_at = self.clock()
        return revision

    def restore(
        self, document_id: str, revision_id: str, *, actor: str = "user"
    ) -> RestoreResult:
        """Ripristina uno snapshot creando prima un backup e poi una revisione."""
        target = self.repos.revisions.require(revision_id)
        if target.document_id != document_id:
            raise ValidationError("La revisione appartiene a un altro documento")

        self._write_pending(document_id)
        backup = self._create_revision(
            document_id,
            actor=actor,
            kind="checkpoint",
            summary=f"Stato prima del ripristino di {revision_id}",
        )
        state = decode_snapshot(self.repos.revisions.load_snapshot(revision_id))
        sections = _sections_from_state(document_id, state)
        blocks = _blocks_from_state(document_id, state)
        document = state["document"]
        self.repos.content.replace(
            document_id,
            title=str(document.get("title", "")),
            metadata=dict(document.get("metadata") or {}),
            sections=sections,
            blocks=blocks,
            now=self._stamp(seconds=True),
        )
        revision = self._create_revision(
            document_id,
            actor=actor,
            kind="restore",
            summary=f"Ripristino del {target.created_at}",
            base_revision_id=revision_id,
        )
        self._buffers.pop(document_id, None)
        return RestoreResult(revision=revision, backup=backup, target=target)

    def history(self, document_id: str, limit: int = 50) -> list[Revision]:
        return self.repos.revisions.list_for_document(document_id, limit)

    def diff(self, revision_id: str) -> str:
        revision = self.repos.revisions.require(revision_id)
        target = decode_snapshot(self.repos.revisions.load_snapshot(revision_id))
        previous = self.repos.revisions.previous(revision)
        if previous is None:
            base: dict[str, Any] = {
                "document": {"title": ""},
                "sections": [],
                "blocks": [],
            }
            label = "vuoto"
        else:
            base = decode_snapshot(self.repos.revisions.load_snapshot(previous.id))
            label = previous.id
        return "\n".join(
            difflib.unified_diff(
                flatten_snapshot(base),
                flatten_snapshot(target),
                fromfile=label,
                tofile=revision.id,
                lineterm="",
            )
        )

    def prune(
        self, document_id: str | None = None, *, policy: RetentionPolicy | None = None
    ) -> PruneResult:
        policy = policy or self.retention
        revisions = self.repos.revisions.list_all(document_id)
        if not revisions:
            return PruneResult(0, 0, 0, 0)
        deletions = select_deletions(
            revisions, now=self.wall_clock(), policy=policy
        )
        freed = sum(item.size_bytes for item in revisions if item.id in deletions)
        for revision_id in deletions:
            self.repos.revisions.delete(revision_id)
        remaining = self.repos.revisions.list_all(document_id)
        return PruneResult(
            deleted=len(deletions),
            bytes_freed=freed,
            remaining_bytes=sum(item.size_bytes for item in remaining),
            remaining=len(remaining),
        )

    # --- costruzione snapshot -------------------------------------------

    def snapshot_state(self, document_id: str) -> dict[str, Any]:
        document, sections, blocks = self.repos.content.load(document_id)
        return {
            "snapshot_version": SNAPSHOT_VERSION,
            "created_at": self._stamp(),
            "document": {
                "id": document.id,
                "title": document.title,
                "rev_counter": document.rev_counter,
                "metadata": document.metadata,
            },
            "sections": [
                {
                    "id": section.id,
                    "parent_id": section.parent_id,
                    "order_index": section.order_index,
                    "title": section.title,
                    "collapsed": section.collapsed,
                    "bookmarked": section.bookmarked,
                    "updated_at": section.updated_at,
                }
                for section in sections
            ],
            "blocks": [
                {
                    "id": block.id,
                    "section_id": block.section_id,
                    "order_index": block.order_index,
                    "type": block.type,
                    "text": block.text,
                    "attrs": block.attrs,
                    "updated_at": block.updated_at,
                }
                for block in blocks
            ],
        }

    # --- helper ---------------------------------------------------------

    def _create_revision(
        self,
        document_id: str,
        *,
        actor: str = "user",
        kind: str = "autosave",
        summary: str = "",
        base_revision_id: str | None = None,
    ) -> Revision:
        state = self.snapshot_state(document_id)
        return self.repos.revisions.create(
            document_id,
            encode_snapshot(state),
            actor=actor,
            kind=kind,
            summary=summary,
            base_revision_id=base_revision_id,
            created_at=state["created_at"],
        )

    def _buffer(self, document_id: str) -> _Buffer:
        return self._buffers.setdefault(document_id, _Buffer())

    def _stamp(self, *, seconds: bool = False) -> str:
        spec = "seconds" if seconds else "microseconds"
        return self.wall_clock().isoformat(timespec=spec)


def _sections_from_state(
    document_id: str, state: dict[str, Any]
) -> list[Section]:
    sections: list[Section] = []
    for item in state["sections"]:
        sections.append(
            Section(
                id=str(item["id"]),
                document_id=document_id,
                parent_id=item.get("parent_id"),
                order_index=int(item.get("order_index", 0)),
                title=str(item.get("title", "")),
                collapsed=bool(item.get("collapsed", False)),
                bookmarked=bool(item.get("bookmarked", False)),
                deleted=False,
                updated_at=str(item.get("updated_at", "")),
            )
        )
    return sections


def _blocks_from_state(document_id: str, state: dict[str, Any]) -> list[Block]:
    blocks: list[Block] = []
    for item in state["blocks"]:
        attrs = item.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise SnapshotError("Attributi di blocco non validi nello snapshot")
        blocks.append(
            Block(
                id=str(item["id"]),
                document_id=document_id,
                section_id=str(item["section_id"]),
                order_index=int(item.get("order_index", 0)),
                type=str(item.get("type", "paragraph")),
                text=str(item.get("text", "")),
                attrs=attrs,
                deleted=False,
                updated_at=str(item.get("updated_at", "")),
            )
        )
    return blocks


def database_size(conn: sqlite3.Connection) -> int:
    """Dimensione del file database in byte (pagine allocate × dimensione)."""
    page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
    page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
    return page_count * page_size
