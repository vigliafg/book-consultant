"""Retention delle revisioni: diradamento nel tempo e cap di dimensione.

Le regole sono pure e testabili senza database: prendono l'elenco delle
revisioni e restituiscono gli ID da eliminare. Le revisioni "pinned"
(checkpoint, restore, import, export) non vengono mai eliminate; il cap
agisce solo sulle `autosave`, a partire dalle più vecchie.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .models import Revision


@dataclass(frozen=True)
class RetentionPolicy:
    max_bytes: int = 500 * 1024 * 1024
    recent_window: timedelta = timedelta(hours=1)
    recent_bucket: timedelta = timedelta(seconds=10)
    day_window: timedelta = timedelta(days=1)
    day_bucket: timedelta = timedelta(minutes=1)
    old_bucket: timedelta = timedelta(hours=1)


def parse_timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        return stamp.replace(tzinfo=UTC)
    return stamp


def select_deletions(
    revisions: Sequence[Revision],
    *,
    now: datetime,
    policy: RetentionPolicy,
) -> set[str]:
    groups: dict[str, list[Revision]] = defaultdict(list)
    for revision in revisions:
        groups[revision.document_id].append(revision)

    deletions: set[str] = set()
    for group in groups.values():
        deletions |= _thin(group, now=now, policy=policy)
    deletions |= _cap(revisions, deletions, policy=policy)
    return deletions


def _thin(
    revisions: Sequence[Revision],
    *,
    now: datetime,
    policy: RetentionPolicy,
) -> set[str]:
    """Tiene la revisione più recente di ogni finestra; elimina le altre."""
    ordered = sorted(
        revisions,
        key=lambda item: (parse_timestamp(item.created_at), item.id),
        reverse=True,
    )
    keep: set[str] = set()
    seen: set[tuple[int, int]] = set()
    for revision in ordered:
        if revision.is_pinned:
            keep.add(revision.id)
            continue
        bucket = _bucket(revision.created_at, now=now, policy=policy)
        if bucket in seen:
            continue
        seen.add(bucket)
        keep.add(revision.id)
    return {item.id for item in ordered if item.id not in keep}


def _bucket(
    created_at: str, *, now: datetime, policy: RetentionPolicy
) -> tuple[int, int]:
    moment = parse_timestamp(created_at)
    age = now - moment
    if age < policy.recent_window:
        size = int(policy.recent_bucket.total_seconds())
        return (0, int(moment.timestamp()) // size)
    if age < policy.day_window:
        size = int(policy.day_bucket.total_seconds())
        return (1, int(moment.timestamp()) // size)
    size = int(policy.old_bucket.total_seconds())
    return (2, int(moment.timestamp()) // size)


def _cap(
    revisions: Sequence[Revision],
    deletions: set[str],
    *,
    policy: RetentionPolicy,
) -> set[str]:
    extra: set[str] = set()
    remaining = [item for item in revisions if item.id not in deletions]
    total = sum(item.size_bytes for item in remaining)
    candidates = sorted(
        (item for item in remaining if not item.is_pinned),
        key=lambda item: (parse_timestamp(item.created_at), item.id),
    )
    for revision in candidates:
        if total <= policy.max_bytes:
            break
        total -= revision.size_bytes
        extra.add(revision.id)
    return extra
