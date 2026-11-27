from __future__ import annotations

from datetime import UTC, datetime, timedelta

from book_consultant.models import Revision
from book_consultant.retention import (
    RetentionPolicy,
    parse_timestamp,
    select_deletions,
)

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def _revision(
    when: datetime,
    *,
    kind: str = "autosave",
    size: int = 100,
    document_id: str = "doc_1",
) -> Revision:
    return Revision(
        id=f"rev_{when.timestamp()}_{kind}_{size}",
        document_id=document_id,
        created_at=when.isoformat(timespec="microseconds"),
        actor="user",
        kind=kind,
        base_revision_id=None,
        schema_version=1,
        summary="",
        size_bytes=size,
    )


def test_parse_timestamp_assumes_utc_for_naive_values():
    assert parse_timestamp("2026-11-27T12:00:00").tzinfo == UTC


def test_empty_selection():
    assert select_deletions([], now=NOW, policy=RetentionPolicy()) == set()


def test_pinned_revisions_are_never_thinned():
    revisions = [
        _revision(NOW - timedelta(days=30), kind="checkpoint"),
        _revision(NOW - timedelta(days=20), kind="restore"),
        _revision(NOW - timedelta(days=10), kind="import"),
        _revision(NOW - timedelta(days=5), kind="export"),
    ]
    assert select_deletions(revisions, now=NOW, policy=RetentionPolicy()) == set()


def test_thinning_keeps_newest_in_each_ten_second_bucket():
    revisions = [
        _revision(NOW - timedelta(seconds=55)),
        _revision(NOW - timedelta(seconds=52)),
        _revision(NOW - timedelta(seconds=51)),
    ]
    deleted = select_deletions(revisions, now=NOW, policy=RetentionPolicy())
    assert deleted == {revisions[0].id, revisions[1].id}


def test_thinning_uses_minutes_after_one_hour():
    revisions = [
        _revision(NOW - timedelta(hours=2, seconds=30)),
        _revision(NOW - timedelta(hours=2, seconds=1)),
        _revision(NOW - timedelta(hours=2, minutes=2)),
    ]
    deleted = select_deletions(revisions, now=NOW, policy=RetentionPolicy())
    assert deleted == {revisions[0].id}


def test_thinning_uses_hours_after_one_day():
    revisions = [
        _revision(NOW - timedelta(days=2, minutes=59)),
        _revision(NOW - timedelta(days=2, minutes=58)),
        _revision(NOW - timedelta(days=2, hours=2)),
    ]
    deleted = select_deletions(revisions, now=NOW, policy=RetentionPolicy())
    assert deleted == {revisions[0].id}


def test_documents_are_thinned_independently():
    first = [
        _revision(NOW - timedelta(seconds=55), document_id="doc_a"),
        _revision(NOW - timedelta(seconds=54), document_id="doc_a"),
    ]
    second = [
        _revision(NOW - timedelta(seconds=55), document_id="doc_b"),
        _revision(NOW - timedelta(seconds=54), document_id="doc_b"),
    ]
    deleted = select_deletions(
        first + second, now=NOW, policy=RetentionPolicy()
    )
    assert deleted == {first[0].id, second[0].id}


def test_cap_deletes_oldest_autosaves_first():
    policy = RetentionPolicy(max_bytes=250)
    revisions = [
        _revision(NOW - timedelta(hours=hours), size=100) for hours in range(1, 10)
    ]
    deleted = select_deletions(revisions, now=NOW, policy=policy)
    remaining = [item for item in revisions if item.id not in deleted]
    assert len(remaining) == 2
    assert sum(item.size_bytes for item in remaining) <= 250
    assert {item.id for item in remaining} == {revisions[0].id, revisions[1].id}


def test_cap_never_deletes_pinned_revisions():
    policy = RetentionPolicy(max_bytes=10)
    revisions = [
        _revision(NOW - timedelta(hours=2), kind="checkpoint", size=1000),
        _revision(NOW - timedelta(hours=1), size=100),
    ]
    deleted = select_deletions(revisions, now=NOW, policy=policy)
    assert deleted == {revisions[1].id}
    assert revisions[0].id not in deleted
