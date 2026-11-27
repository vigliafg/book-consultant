from __future__ import annotations

import json
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from book_consultant.db import open_database
from book_consultant.repo import NotFound, Repositories, ValidationError
from book_consultant.retention import RetentionPolicy
from book_consultant.versioning import (
    SnapshotError,
    VersioningService,
    database_size,
    decode_snapshot,
    encode_snapshot,
    upgrade_snapshot,
)


class FakeClock:
    def __init__(self) -> None:
        self.monotonic = 1_000_000.0
        self.wall = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)

    def advance(self, seconds: float) -> None:
        self.monotonic += seconds
        self.wall += timedelta(seconds=seconds)

    def now(self) -> float:
        return self.monotonic

    def wall_now(self) -> datetime:
        return self.wall


@dataclass
class Env:
    conn: object
    repos: Repositories
    project: object
    document: object
    section: object
    block: object
    clock: FakeClock
    service: VersioningService


@pytest.fixture()
def env(tmp_path):
    conn = open_database(tmp_path / "versioning.db")
    repos = Repositories.from_connection(conn)
    project = repos.projects.create("Libro")
    document = repos.documents.create(project.id, "Bozza")
    section = repos.sections.create(document.id, "Capitolo 1")
    block = repos.blocks.create(document.id, section.id, "paragraph", "testo iniziale")
    clock = FakeClock()
    service = VersioningService(
        conn, clock=clock.now, wall_clock=clock.wall_now
    )
    yield Env(conn, repos, project, document, section, block, clock, service)
    conn.close()


def _text(env: Env, block_id: str | None = None) -> str:
    return env.repos.blocks.require(block_id or env.block.id).text


# --- snapshot ---------------------------------------------------------------


def test_snapshot_roundtrip(env):
    child = env.repos.sections.create(env.document.id, "Paragrafo", env.section.id)
    env.repos.blocks.create(env.document.id, child.id, "quote", "citazione")
    state = env.service.snapshot_state(env.document.id)

    restored = decode_snapshot(encode_snapshot(state))

    assert restored["snapshot_version"] == 1
    assert restored["document"]["title"] == "Bozza"
    assert {s["id"] for s in restored["sections"]} == {
        env.section.id,
        child.id,
    }
    assert {b["text"] for b in restored["blocks"]} == {"testo iniziale", "citazione"}
    assert (
        next(s for s in restored["sections"] if s["id"] == child.id)["parent_id"]
        == env.section.id
    )


def test_snapshot_is_compressed(env):
    body = "paragrafo ripetuto " * 200
    for _ in range(40):
        env.repos.blocks.create(env.document.id, env.section.id, "paragraph", body)
    state = env.service.snapshot_state(env.document.id)
    raw = json.dumps(state, ensure_ascii=False).encode("utf-8")
    compressed = encode_snapshot(state)
    assert len(compressed) < len(raw)
    assert zlib.decompress(compressed)


def test_snapshot_state_excludes_deleted(env):
    env.repos.blocks.soft_delete(env.block.id)
    state = env.service.snapshot_state(env.document.id)
    assert state["blocks"] == []


def test_upgrade_rejects_future_version(env):
    state = env.service.snapshot_state(env.document.id)
    state["snapshot_version"] = 99
    with pytest.raises(SnapshotError):
        upgrade_snapshot(state)


def test_upgrade_rejects_missing_version(env):
    state = env.service.snapshot_state(env.document.id)
    del state["snapshot_version"]
    with pytest.raises(SnapshotError):
        upgrade_snapshot(state)


def test_decode_rejects_garbage():
    with pytest.raises(SnapshotError):
        decode_snapshot(b"non compresso")


# --- durevolezza ------------------------------------------------------------


def test_stage_and_flush_writes(env):
    env.service.stage_text(env.document.id, env.block.id, "nuovo testo")

    assert env.service.has_pending(env.document.id)
    result = env.service.flush(env.document.id)

    assert result.written == 1
    assert result.skipped == []
    assert _text(env) == "nuovo testo"
    assert env.repos.documents.require(env.document.id).rev_counter == 1
    assert result.revision is not None
    assert result.revision.kind == "autosave"
    assert not env.service.has_pending(env.document.id)


def test_flush_skips_unknown_block(env):
    env.service.stage_text(env.document.id, "blk_missing", "testo")
    result = env.service.flush(env.document.id)
    assert result.written == 0
    assert result.skipped == ["blk_missing"]
    assert result.revision is None
    assert env.repos.revisions.count(env.document.id) == 0


def test_debounce_waits_for_quiet_window(env):
    env.service.stage_text(env.document.id, env.block.id, "prima")
    env.clock.advance(1.0)
    env.service.stage_text(env.document.id, env.block.id, "seconda")
    env.clock.advance(0.6)

    assert env.service.flush_due() == []
    assert _text(env) == "testo iniziale"

    env.clock.advance(1.0)
    results = env.service.flush_due()

    assert len(results) == 1
    assert results[0].written == 1
    assert _text(env) == "seconda"


def test_crash_before_flush_keeps_last_durable_text(env, tmp_path):
    env.service.stage_text(env.document.id, env.block.id, "non salvato")
    # Crash simulato: il buffer in memoria sparisce, il DB resta com'era.
    env.service = VersioningService(
        env.conn, clock=env.clock.now, wall_clock=env.clock.wall_now
    )
    assert _text(env) == "testo iniziale"

    env.service.stage_text(env.document.id, env.block.id, "recuperato")
    env.service.flush(env.document.id)

    fresh = open_database(tmp_path / "versioning.db")
    try:
        assert fresh.execute(
            "SELECT text FROM blocks WHERE id = ?", (env.block.id,)
        ).fetchone()[0] == "recuperato"
    finally:
        fresh.close()


def test_flush_all_writes_every_document(env):
    second = env.repos.documents.create(env.project.id, "Secondo")
    section = env.repos.sections.create(second.id, "Sezione")
    block = env.repos.blocks.create(second.id, section.id, "paragraph", "vecchio")

    env.service.stage_text(env.document.id, env.block.id, "uno")
    env.service.stage_text(second.id, block.id, "due")

    results = env.service.flush_all()

    assert {result.document_id for result in results} == {
        env.document.id,
        second.id,
    }
    assert _text(env) == "uno"
    assert env.repos.blocks.require(block.id).text == "due"


# --- autosave e checkpoint --------------------------------------------------


def test_autosave_coalesces_within_interval(env):
    env.service.stage_text(env.document.id, env.block.id, "uno")
    first = env.service.flush(env.document.id)
    assert first.revision is not None

    env.clock.advance(5.0)
    env.service.stage_text(env.document.id, env.block.id, "due")
    second = env.service.flush(env.document.id)
    assert second.revision is None
    assert env.repos.revisions.count(env.document.id) == 1

    env.clock.advance(5.5)
    env.service.stage_text(env.document.id, env.block.id, "tre")
    third = env.service.flush(env.document.id)
    assert third.revision is not None
    assert env.repos.revisions.count(env.document.id) == 2


def test_checkpoint_is_pinned_and_contains_latest_text(env):
    env.service.stage_text(env.document.id, env.block.id, "prima del checkpoint")

    revision = env.service.checkpoint(env.document.id, summary="manuale")

    assert revision.kind == "checkpoint"
    assert revision.is_pinned
    assert revision.summary == "manuale"
    assert _text(env) == "prima del checkpoint"
    state = decode_snapshot(env.repos.revisions.load_snapshot(revision.id))
    assert state["blocks"][0]["text"] == "prima del checkpoint"


def test_history_is_newest_first(env):
    env.service.checkpoint(env.document.id)
    env.clock.advance(1)
    env.service.checkpoint(env.document.id)
    history = env.service.history(env.document.id)
    assert len(history) == 2
    assert history[0].created_at > history[1].created_at


# --- restore ----------------------------------------------------------------


def test_restore_is_non_destructive(env):
    env.service.checkpoint(env.document.id, summary="versione A")
    version_a = env.service.history(env.document.id)[0]

    env.clock.advance(10)
    env.service.stage_text(env.document.id, env.block.id, "versione B")
    env.service.flush(env.document.id)
    env.service.checkpoint(env.document.id, summary="versione B")

    result = env.service.restore(env.document.id, version_a.id)

    assert _text(env) == "testo iniziale"
    assert result.revision.kind == "restore"
    assert result.revision.base_revision_id == version_a.id
    assert result.backup.kind == "checkpoint"
    assert result.backup.is_pinned

    # Il backup contiene la versione B: il ripristino è reversibile.
    env.service.restore(env.document.id, result.backup.id)
    assert _text(env) == "versione B"


def test_restore_preserves_ids_and_hierarchy(env):
    child = env.repos.sections.create(
        env.document.id, "Sottosezione", env.section.id
    )
    child_block = env.repos.blocks.create(
        env.document.id, child.id, "paragraph", "figlio"
    )
    revision = env.service.checkpoint(env.document.id)

    env.repos.sections.soft_delete(env.section.id)
    assert env.repos.sections.get(env.section.id) is None

    env.service.restore(env.document.id, revision.id)

    restored = env.repos.sections.require(env.section.id)
    assert restored.parent_id is None
    restored_child = env.repos.sections.require(child.id)
    assert restored_child.parent_id == env.section.id
    assert env.repos.blocks.require(env.block.id).text == "testo iniziale"
    assert env.repos.blocks.require(child_block.id).text == "figlio"


def test_restore_rejects_other_document(env):
    other = env.repos.documents.create(env.project.id, "Altro")
    revision = env.service.checkpoint(env.document.id)
    with pytest.raises(ValidationError):
        env.service.restore(other.id, revision.id)


def test_restore_rejects_missing_revision(env):
    with pytest.raises(NotFound):
        env.service.restore(env.document.id, "rev_missing")


def test_restore_brings_back_soft_deleted_block(env):
    revision = env.service.checkpoint(env.document.id)
    env.repos.blocks.soft_delete(env.block.id)
    assert env.repos.blocks.get(env.block.id) is None

    env.service.restore(env.document.id, revision.id)

    assert env.repos.blocks.require(env.block.id).text == "testo iniziale"


# --- diff e metriche --------------------------------------------------------


def test_diff_between_consecutive_revisions(env):
    env.service.checkpoint(env.document.id)
    env.clock.advance(1)
    env.service.stage_text(env.document.id, env.block.id, "testo modificato")
    latest = env.service.checkpoint(env.document.id)

    diff = env.service.diff(latest.id)

    assert "-testo iniziale" in diff
    assert "+testo modificato" in diff


def test_database_size_is_positive(env):
    assert database_size(env.conn) > 0


# --- retention --------------------------------------------------------------


def _revision(env, when: datetime, *, kind="autosave", size=100):
    return env.repos.revisions.create(
        env.document.id,
        b"x" * size,
        kind=kind,
        created_at=when.isoformat(timespec="microseconds"),
    )


def test_prune_thins_autosaves_but_keeps_pinned(env):
    now = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    env.clock.wall = now
    env.clock.monotonic = 1_000_000.0

    old_recent = _revision(env, now - timedelta(seconds=125))
    kept_recent = _revision(env, now - timedelta(seconds=122))
    old_recent_b = _revision(env, now - timedelta(minutes=59, seconds=59))
    kept_recent_b = _revision(env, now - timedelta(minutes=59, seconds=55))
    kept_day = _revision(env, now - timedelta(hours=1, minutes=30))
    checkpoint = _revision(env, now - timedelta(hours=2), kind="checkpoint")

    result = env.service.prune(env.document.id)

    remaining = {item.id for item in env.repos.revisions.list_all(env.document.id)}
    assert remaining == {
        kept_recent.id,
        kept_recent_b.id,
        kept_day.id,
        checkpoint.id,
    }
    assert old_recent.id not in remaining
    assert old_recent_b.id not in remaining
    assert result.deleted == 2
    assert result.bytes_freed == 200
    assert result.remaining == 4


def test_prune_cap_spares_checkpoints(env):
    now = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    env.clock.wall = now
    policy = RetentionPolicy(max_bytes=250)
    env.service.retention = policy

    checkpoint = _revision(env, now - timedelta(hours=10), kind="checkpoint")
    autosaves = [
        _revision(env, now - timedelta(hours=hours)) for hours in range(1, 10)
    ]

    result = env.service.prune(env.document.id)

    remaining = env.repos.revisions.list_all(env.document.id)
    assert checkpoint.id in {item.id for item in remaining}
    assert len([item for item in remaining if item.kind == "autosave"]) == 1
    assert result.remaining_bytes <= 250
    assert result.remaining == 2
    assert autosaves[0].id in {item.id for item in remaining}


def test_prune_with_no_revisions(env):
    result = env.service.prune(env.document.id)
    assert result.deleted == 0
    assert result.remaining == 0
