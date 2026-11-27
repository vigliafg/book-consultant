"""Modelli tipizzati delle entità persistenti."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

# Versione del formato degli snapshot delle revisioni. Diversa da
# `SCHEMA_VERSION`: qui cambia la forma del JSON, non le tabelle SQLite.
SNAPSHOT_VERSION = 1


def _json_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    author: str
    created_at: str
    updated_at: str
    settings: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Project:
        return cls(
            id=row["id"],
            name=row["name"],
            author=row["author"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            settings=_json_dict(row["settings_json"]),
        )


@dataclass(frozen=True)
class Document:
    id: str
    project_id: str
    title: str
    rev_counter: int
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Document:
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            title=row["title"],
            rev_counter=row["rev_counter"],
            metadata=_json_dict(row["metadata_json"]),
        )


@dataclass(frozen=True)
class Section:
    id: str
    document_id: str
    parent_id: str | None
    order_index: int
    title: str
    collapsed: bool
    bookmarked: bool
    deleted: bool
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Section:
        return cls(
            id=row["id"],
            document_id=row["document_id"],
            parent_id=row["parent_id"],
            order_index=row["order_index"],
            title=row["title"],
            collapsed=bool(row["collapsed"]),
            bookmarked=bool(row["bookmarked"]),
            deleted=bool(row["deleted"]),
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Asset:
    id: str
    project_id: str
    kind: str
    sha256: str
    rel_path: str
    mime: str
    width: int | None
    height: int | None
    caption: str
    alt: str
    prompt: str
    origin: str
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Asset:
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            kind=row["kind"],
            sha256=row["sha256"],
            rel_path=row["rel_path"],
            mime=row["mime"],
            width=row["width"],
            height=row["height"],
            caption=row["caption"],
            alt=row["alt"],
            prompt=row["prompt"],
            origin=row["origin"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Source:
    id: str
    project_id: str
    kind: str
    title: str
    origin_path: str | None
    stored_path: str | None
    sha256: str | None
    mime: str
    status: str
    extracted_text: str | None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Source:
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            kind=row["kind"],
            title=row["title"],
            origin_path=row["origin_path"],
            stored_path=row["stored_path"],
            sha256=row["sha256"],
            mime=row["mime"],
            status=row["status"],
            extracted_text=row["extracted_text"],
            metadata=_json_dict(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Session:
    id: str
    project_id: str
    title: str
    started_at: str
    ended_at: str | None
    summary: str
    last_agent: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Session:
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            title=row["title"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            summary=row["summary"],
            last_agent=row["last_agent"],
        )


@dataclass(frozen=True)
class Message:
    id: str
    session_id: str
    role: str
    agent: str | None
    content: str
    meta: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Message:
        return cls(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            agent=row["agent"],
            content=row["content"],
            meta=_json_dict(row["meta_json"]),
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Revision:
    id: str
    document_id: str
    created_at: str
    actor: str
    kind: str
    base_revision_id: str | None
    schema_version: int
    summary: str
    size_bytes: int

    @property
    def is_pinned(self) -> bool:
        """Le revisioni che la retention non deve mai eliminare."""
        return self.kind != "autosave"

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Revision:
        return cls(
            id=row["id"],
            document_id=row["document_id"],
            created_at=row["created_at"],
            actor=row["actor"],
            kind=row["kind"],
            base_revision_id=row["base_revision_id"],
            schema_version=row["schema_version"],
            summary=row["summary"],
            size_bytes=int(row["size_bytes"]),
        )


@dataclass(frozen=True)
class Block:
    id: str
    document_id: str
    section_id: str
    order_index: int
    type: str
    text: str
    attrs: dict[str, Any] = field(default_factory=dict)
    deleted: bool = False
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Block:
        return cls(
            id=row["id"],
            document_id=row["document_id"],
            section_id=row["section_id"],
            order_index=row["order_index"],
            type=row["type"],
            text=row["text"],
            attrs=_json_dict(row["attrs_json"]),
            deleted=bool(row["deleted"]),
            updated_at=row["updated_at"],
        )
