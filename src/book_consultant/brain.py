"""Second Brain: struttura, testi, ricerca e contesto per gli agenti.

Facade unica, sempre disponibile: la UI e gli agenti leggono da qui, non
direttamente dalle tabelle. L'indice FTS5 è derivato e si ricostruisce ai
checkpoint (`reindex_project`) o per singolo documento/fonte.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .db.schema import now_iso
from .models import Block, Section, Source
from .repo import Repositories, ValidationError

BRAIN_JSON_SCHEMA = "book-consultant/brain"
BRAIN_JSON_VERSION = 1


def block_hash(block: Block) -> str:
    payload = json.dumps(
        {"type": block.type, "text": block.text, "attrs": block.attrs},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class Brain:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.repos = Repositories.from_connection(conn)

    # --- lettura --------------------------------------------------------

    def outline(self, document_id: str, depth: int = 2) -> list[dict[str, Any]]:
        sections = self.repos.sections.list_for_document(document_id)
        counts = self.repos.blocks.count_by_section(document_id)
        by_parent: dict[str | None, list[Section]] = {}
        for section in sections:
            by_parent.setdefault(section.parent_id, []).append(section)
        for group in by_parent.values():
            group.sort(key=lambda item: (item.order_index, item.id))

        def build(parent_id: str | None, level: int) -> list[dict[str, Any]]:
            nodes: list[dict[str, Any]] = []
            for section in by_parent.get(parent_id, []):
                children = build(section.id, level + 1) if level < depth else []
                nodes.append(
                    {
                        "id": section.id,
                        "title": section.title,
                        "order_index": section.order_index,
                        "collapsed": section.collapsed,
                        "bookmarked": section.bookmarked,
                        "block_count": counts.get(section.id, 0),
                        "has_children": bool(by_parent.get(section.id)),
                        "children": children,
                    }
                )
            return nodes

        return build(None, 1)

    def section(self, section_id: str) -> dict[str, Any]:
        section = self.repos.sections.require(section_id)
        blocks = self.repos.blocks.list_for_section(section_id)
        return {
            "id": section.id,
            "document_id": section.document_id,
            "title": section.title,
            "path": self._path(section),
            "collapsed": section.collapsed,
            "bookmarked": section.bookmarked,
            "block_count": len(blocks),
            "characters": sum(len(block.text) for block in blocks),
            "blocks": [self._block_dict(block) for block in blocks],
        }

    def blocks(self, block_ids: list[str] | tuple[str, ...]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for block_id in block_ids:
            block = self.repos.blocks.get(block_id)
            if block is not None:
                found.append(self._block_dict(block))
        return found

    def search(
        self, project_id: str, query: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        for row in self.repos.index.search(project_id, query, limit):
            if row["ref_kind"] == "section":
                section = self.repos.sections.get(
                    row["ref_id"], include_deleted=True
                )
                title = section.title if section else ""
            else:
                source = self.repos.sources.get(row["ref_id"])
                title = source.title if source else ""
            hits.append(
                {
                    "ref_kind": row["ref_kind"],
                    "ref_id": row["ref_id"],
                    "title": title,
                    "snippet": row["snippet"],
                    "score": float(row["score"]),
                }
            )
        return hits

    def assets(self, project_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": asset.id,
                "kind": asset.kind,
                "sha256": asset.sha256,
                "rel_path": asset.rel_path,
                "mime": asset.mime,
                "width": asset.width,
                "height": asset.height,
                "caption": asset.caption,
                "alt": asset.alt,
                "prompt": asset.prompt,
                "origin": asset.origin,
                "created_at": asset.created_at,
            }
            for asset in self.repos.assets.list_for_project(project_id)
        ]

    def sources(self, project_id: str) -> list[dict[str, Any]]:
        return [self._source_dict(source) for source in self._sources(project_id)]

    def snapshot_json(
        self, project_id: str, *, include_source_text: bool = False
    ) -> dict[str, Any]:
        project = self.repos.projects.require(project_id)
        documents: list[dict[str, Any]] = []
        for document in self.repos.documents.list_for_project(project_id):
            sections = self.repos.sections.list_for_document(document.id)
            blocks = self.repos.blocks.list_for_document(document.id)
            by_section: dict[str, list[Block]] = {}
            for block in blocks:
                by_section.setdefault(block.section_id, []).append(block)
            documents.append(
                {
                    "id": document.id,
                    "title": document.title,
                    "metadata": document.metadata,
                    "sections": self._tree(sections, by_section),
                    "counts": {
                        "sections": len(sections),
                        "blocks": len(blocks),
                        "characters": sum(len(block.text) for block in blocks),
                    },
                }
            )
        return {
            "schema": BRAIN_JSON_SCHEMA,
            "version": BRAIN_JSON_VERSION,
            "generated_at": now_iso(),
            "project": {
                "id": project.id,
                "name": project.name,
                "author": project.author,
                "settings": project.settings,
            },
            "documents": documents,
            "assets": self.assets(project_id),
            "sources": [
                self._source_dict(source, include_text=include_source_text)
                for source in self._sources(project_id)
            ],
        }

    def write_json(self, project_id: str, path: str | Path) -> Path:
        """Scrive il mirror `brain.json` in modo atomico."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        payload = json.dumps(
            self.snapshot_json(project_id), ensure_ascii=False, indent=2
        )
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(target)
        return target

    # --- indice ---------------------------------------------------------

    def reindex_document(self, document_id: str) -> int:
        document = self.repos.documents.require(document_id)
        self.repos.index.delete_document_sections(document_id)
        count = 0
        for section in self.repos.sections.list_for_document(document_id):
            blocks = self.repos.blocks.list_for_section(section.id)
            text = self._section_text(section, blocks)
            self.repos.index.replace(
                document.project_id, "section", section.id, text
            )
            count += 1
        return count

    def index_source(self, source_id: str) -> None:
        source = self.repos.sources.require(source_id)
        text = "\n".join(part for part in (source.title, source.extracted_text) if part)
        self.repos.index.replace(source.project_id, "source", source.id, text)

    def reindex_project(self, project_id: str) -> dict[str, int]:
        self.repos.projects.require(project_id)
        self.repos.index.delete_project(project_id)
        sections = 0
        for document in self.repos.documents.list_for_project(project_id):
            sections += self.reindex_document(document.id)
        sources = 0
        for source in self._sources(project_id):
            self.index_source(source.id)
            sources += 1
        return {"sections": sections, "sources": sources}

    def index_count(self, project_id: str | None = None) -> int:
        return self.repos.index.count(project_id)

    # --- contesto -------------------------------------------------------

    def build_context(
        self,
        project_id: str,
        *,
        document_id: str | None = None,
        query: str = "",
        section_id: str | None = None,
        block_ids: list[str] | tuple[str, ...] = (),
        token_budget: int = 6000,
        source_limit: int = 3,
        session_limit: int = 3,
        depth: int = 2,
    ) -> dict[str, Any]:
        """Contesto pronto per un agente, entro un budget di token stimati."""
        if document_id is None:
            document = self.repos.documents.primary_for_project(project_id)
            if document is None:
                raise ValidationError("Il progetto non ha documenti")
            document_id = document.id

        context: dict[str, Any] = {
            "project_id": project_id,
            "document_id": document_id,
            "outline": self.outline(document_id, depth=depth),
            "section": None,
            "blocks": [],
            "sources": [],
            "sessions": [],
        }
        if query:
            context["query"] = query
        if section_id is not None:
            context["section"] = self.section(section_id)
        if block_ids:
            context["blocks"] = self.blocks(block_ids)

        estimated = _tokens(context)
        trimmed = False
        for candidate in self._context_sources(
            project_id, query=query, limit=source_limit
        ):
            cost = _tokens(candidate)
            if estimated + cost > token_budget:
                trimmed = True
                break
            context["sources"].append(candidate)
            estimated += cost

        for summary in self.repos.sessions.summaries(
            project_id, limit=session_limit
        ):
            cost = _tokens(summary)
            if estimated + cost > token_budget:
                trimmed = True
                break
            context["sessions"].append(summary)
            estimated += cost

        context["budget"] = {
            "limit": token_budget,
            "estimated": estimated,
            "trimmed": trimmed,
        }
        return context

    # --- helper ---------------------------------------------------------

    def _path(self, section: Section) -> list[str]:
        titles = [section.title]
        parent_id = section.parent_id
        guard = 0
        while parent_id is not None and guard < 100:
            parent = self.repos.sections.get(parent_id, include_deleted=True)
            if parent is None:
                break
            titles.append(parent.title)
            parent_id = parent.parent_id
            guard += 1
        return list(reversed(titles))

    def _block_dict(self, block: Block) -> dict[str, Any]:
        return {
            "id": block.id,
            "type": block.type,
            "text": block.text,
            "attrs": block.attrs,
            "hash": block_hash(block),
        }

    def _source_dict(
        self, source: Source, *, include_text: bool = False
    ) -> dict[str, Any]:
        text = source.extracted_text or ""
        return {
            "id": source.id,
            "kind": source.kind,
            "title": source.title,
            "mime": source.mime,
            "status": source.status,
            "origin_path": source.origin_path,
            "stored_path": source.stored_path,
            "sha256": source.sha256,
            "character_count": len(text),
            "metadata": source.metadata,
            "created_at": source.created_at,
            "text": text if include_text else text[:1000],
        }

    def _sources(self, project_id: str) -> list[Source]:
        return self.repos.sources.list_for_project(project_id)

    def _section_text(self, section: Section, blocks: list[Block]) -> str:
        parts = [section.title]
        parts.extend(block.text for block in blocks if block.text)
        return "\n".join(parts)

    def _tree(
        self, sections: list[Section], by_section: dict[str, list[Block]]
    ) -> list[dict[str, Any]]:
        by_parent: dict[str | None, list[Section]] = {}
        for section in sections:
            by_parent.setdefault(section.parent_id, []).append(section)
        for group in by_parent.values():
            group.sort(key=lambda item: (item.order_index, item.id))

        def build(parent_id: str | None) -> list[dict[str, Any]]:
            return [
                {
                    "id": section.id,
                    "title": section.title,
                    "order_index": section.order_index,
                    "collapsed": section.collapsed,
                    "bookmarked": section.bookmarked,
                    "blocks": [
                        {
                            "id": block.id,
                            "type": block.type,
                            "text": block.text,
                            "attrs": block.attrs,
                        }
                        for block in by_section.get(section.id, [])
                    ],
                    "children": build(section.id),
                }
                for section in by_parent.get(parent_id, [])
            ]

        return build(None)

    def _context_sources(
        self, project_id: str, *, query: str, limit: int
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        if query:
            hits = [
                hit
                for hit in self.search(project_id, query, limit=limit * 2)
                if hit["ref_kind"] == "source"
            ]
            if hits:
                return [
                    {
                        "ref_id": hit["ref_id"],
                        "title": hit["title"],
                        "excerpt": hit["snippet"],
                    }
                    for hit in hits[:limit]
                ]
        return [
            {
                "ref_id": source.id,
                "title": source.title,
                "excerpt": (source.extracted_text or "")[:600],
            }
            for source in self._sources(project_id)[:limit]
        ]


def _tokens(value: Any) -> int:
    return max(1, len(json.dumps(value, ensure_ascii=False)) // 4)
