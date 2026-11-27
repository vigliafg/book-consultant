"""Stato dell'editor, indipendente da Flet e testabile su database temporaneo.

La UI costruisce i controlli, ma tutte le decisioni (albero, selezione,
collapse, scritture) passano da qui. Il testo digitato resta in memoria nel
`VersioningService` e diventa durevole con il flush.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from .brain import Brain, block_hash
from .context import EditorContext, TextRange
from .models import Block, Document, Project, Revision, Section
from .repo import Conflict, Repositories, ValidationError
from .versioning import VersioningService


@dataclass(frozen=True)
class SectionNode:
    section: Section
    block_count: int
    children: tuple[SectionNode, ...]


@dataclass(frozen=True)
class OutlineEntry:
    """Riga piatta dell'indice: sezione, profondità e numero di blocchi."""

    section: Section
    depth: int
    block_count: int


class EditorState:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        project_id: str | None = None,
        versioning: VersioningService | None = None,
    ) -> None:
        self.conn = conn
        self.repos = Repositories.from_connection(conn)
        self.versioning = versioning or VersioningService(conn)
        self.brain = Brain(conn)
        self.project: Project | None = None
        self.document: Document | None = None
        self.context = EditorContext()
        if project_id is not None:
            self.open(project_id)
        else:
            self.open_latest()

    # --- apertura -------------------------------------------------------

    @classmethod
    def create(
        cls, conn: sqlite3.Connection, name: str, author: str = ""
    ) -> EditorState:
        repos = Repositories.from_connection(conn)
        project = repos.projects.create(name, author)
        document = repos.documents.create(project.id, "Manoscritto")
        section = repos.sections.create(document.id, "Capitolo 1")
        repos.blocks.create(document.id, section.id, "paragraph", "")
        state = cls(conn, project_id=project.id)
        state.checkpoint("Creazione progetto")
        return state

    def open(self, project_id: str) -> bool:
        project = self.repos.projects.require(project_id)
        document = self.repos.documents.primary_for_project(project_id)
        if document is None:
            document = self.repos.documents.create(project_id, "Manoscritto")
        self.project = project
        self.document = document
        self.context.open_document(document.id)
        return True

    def open_latest(self) -> bool:
        projects = self.repos.projects.list()
        if not projects:
            return False
        return self.open(projects[0].id)

    @property
    def is_open(self) -> bool:
        return self.project is not None and self.document is not None

    # --- struttura ------------------------------------------------------

    def tree(self) -> list[SectionNode]:
        if self.document is None:
            return []
        document = self.document
        sections = self.repos.sections.list_for_document(document.id)
        counts = self.repos.blocks.count_by_section(document.id)
        by_parent: dict[str | None, list[Section]] = {}
        for section in sections:
            by_parent.setdefault(section.parent_id, []).append(section)
        for group in by_parent.values():
            group.sort(key=lambda item: (item.order_index, item.id))

        def build(parent_id: str | None) -> list[SectionNode]:
            return [
                SectionNode(
                    section=section,
                    block_count=counts.get(section.id, 0),
                    children=tuple(build(section.id)),
                )
                for section in by_parent.get(parent_id, [])
            ]

        return build(None)

    def blocks(self, section_id: str) -> list[Block]:
        return self.repos.blocks.list_for_section(section_id)

    def outline(self) -> list[OutlineEntry]:
        """Indice piatto in ordine di lettura, con profondità per l'indentazione."""
        entries: list[OutlineEntry] = []

        def walk(nodes: tuple[SectionNode, ...], depth: int) -> None:
            for node in nodes:
                entries.append(
                    OutlineEntry(
                        section=node.section,
                        depth=depth,
                        block_count=node.block_count,
                    )
                )
                walk(node.children, depth + 1)

        walk(tuple(self.tree()), 0)
        return entries

    def add_section(self, title: str = "", parent_id: str | None = None) -> Section:
        document = self._require_document()
        return self.repos.sections.create(
            document.id, title.strip() or "Nuova sezione", parent_id
        )

    def add_block(
        self,
        section_id: str,
        text: str = "",
        block_type: str = "paragraph",
    ) -> Block:
        document = self._require_document()
        return self.repos.blocks.create(
            document.id, section_id, block_type, text
        )

    def toggle_section(self, section_id: str) -> bool:
        section = self.repos.sections.require(section_id)
        updated = self.repos.sections.set_collapsed(
            section_id, not section.collapsed
        )
        return updated.collapsed

    def collapse_all(self) -> int:
        document = self._require_document()
        return self.repos.sections.set_collapsed_for_document(document.id, True)

    def expand_all(self) -> int:
        document = self._require_document()
        return self.repos.sections.set_collapsed_for_document(document.id, False)

    def focus_section(self, section_id: str) -> bool:
        """Espande la sezione e i suoi antenati, collassa tutte le altre."""
        section = self.repos.sections.require(section_id)
        if section.document_id != self._require_document().id:
            raise ValidationError("La sezione appartiene a un altro documento")
        self.repos.sections.set_collapsed_for_document(section.document_id, True)
        current: Section | None = section
        seen: set[str] = set()
        while current is not None and current.id not in seen:
            seen.add(current.id)
            self.repos.sections.set_collapsed(current.id, False)
            current = (
                self.repos.sections.get(current.parent_id)
                if current.parent_id is not None
                else None
            )
        return True

    def toggle_bookmark(self, section_id: str) -> bool:
        section = self.repos.sections.require(section_id)
        updated = self.repos.sections.set_bookmarked(
            section_id, not section.bookmarked
        )
        return updated.bookmarked

    def bookmarks(self) -> list[OutlineEntry]:
        return [entry for entry in self.outline() if entry.section.bookmarked]

    def rename_section(self, section_id: str, title: str) -> Section:
        return self.repos.sections.update_title(section_id, title)

    # --- testo e selezione ---------------------------------------------

    def set_block_text(self, block_id: str, text: str) -> None:
        document = self._require_document()
        block = self.repos.blocks.require(block_id)
        if block.document_id != document.id:
            raise ValidationError("Il blocco appartiene a un altro documento")
        self.versioning.stage_text(document.id, block_id, text)

    def toggle_block(self, block_id: str) -> bool:
        if self.repos.blocks.get(block_id) is None:
            return False
        return self.context.toggle_block(block_id)

    def select_only(self, block_id: str) -> None:
        self.context.replace_blocks([block_id])

    def clear_selection(self) -> None:
        self.context.clear()

    @property
    def selection(self) -> set[str]:
        return set(self.context.blocks)

    def selected_blocks(self) -> list[Block]:
        if not self.context.blocks:
            return []
        ordered = self._reading_blocks()
        return [block for block in ordered if block.id in self.context.blocks]

    # --- contesto -------------------------------------------------------

    def select_section(
        self, section_id: str, *, toggle: bool = False, extend: bool = False
    ) -> tuple[str, ...]:
        section = self.repos.sections.require(section_id)
        if section.document_id != self._require_document().id:
            raise ValidationError("La sezione appartiene a un altro documento")
        if extend:
            ordered = [entry.section.id for entry in self.outline()]
            self.context.extend_sections(ordered, section_id)
        elif toggle:
            self.context.toggle_section(section_id)
        else:
            self.context.select_section(section_id)
        return self.context.sections

    def selected_sections(self) -> list[Section]:
        if not self.context.sections:
            return []
        ordered = [entry.section for entry in self.outline()]
        return [section for section in ordered if section.id in self.context.sections]

    def focus_block(
        self,
        block_id: str,
        *,
        caret: int = 0,
        selection: TextRange | None = None,
    ) -> None:
        block = self.repos.blocks.get(block_id)
        if block is None or block.document_id != self._require_document().id:
            raise ValidationError("Il blocco appartiene a un altro documento")
        self.context.focus_block(block_id, caret=caret, selection=selection)

    def update_caret(
        self,
        block_id: str,
        *,
        caret: int = 0,
        selection: TextRange | None = None,
    ) -> None:
        """Aggiornamento leggero durante la digitazione o il trascinamento."""
        self.context.update_caret(block_id, caret=caret, selection=selection)

    def blur_block(self) -> None:
        self.context.blur()

    def context_chip(self) -> str:
        if not self.is_open:
            return ""
        blocks = self._reading_blocks()
        positions = {block.id: index for index, block in enumerate(blocks, 1)}
        outline = self.outline()
        section_positions = {
            entry.section.id: index
            for index, entry in enumerate(outline, 1)
        }
        titles = {entry.section.id: entry.section.title for entry in outline}
        return self.context.describe(
            block_positions=positions,
            section_positions=section_positions,
            section_titles=titles,
        )

    def context_payload(self) -> dict[str, Any]:
        """Contesto pronto per l'agente: target, testo, revisione e hash."""
        if not self.is_open:
            return {}
        assert self.document is not None
        blocks = self._reading_blocks()
        indexed = {
            block.id: (index, block)
            for index, block in enumerate(blocks, 1)
        }
        outline = self.outline()
        latest = self.repos.revisions.latest(self.document.id)
        payload: dict[str, Any] = self.context.to_payload()
        payload["revision_id"] = latest.id if latest is not None else None
        payload["chip"] = self.context_chip()
        active = indexed.get(self.context.active_block_id or "")
        payload["active_block"] = (
            self._block_payload(*active) if active is not None else None
        )
        payload["blocks"] = [
            self._block_payload(*indexed[block_id])
            for block_id in self.context.blocks
            if block_id in indexed
        ]
        payload["sections"] = [
            self._section_payload(entry, blocks, index)
            for index, entry in enumerate(outline, 1)
            if entry.section.id in self.context.sections
        ]
        payload["outline"] = [
            {
                "id": entry.section.id,
                "title": entry.section.title,
                "depth": entry.depth,
            }
            for entry in outline
        ]
        selection = self.context.text_selection
        if (
            active is not None
            and selection is not None
            and not selection.is_collapsed
        ):
            payload["text_selection"] = {
                "block_id": active[1].id,
                "start": selection.start,
                "end": selection.end,
                "text": active[1].text[selection.start : selection.end],
            }
        return payload

    def check_target(
        self,
        block_id: str,
        *,
        expected_hash: str | None = None,
        base_revision_id: str | None = None,
    ) -> Block:
        """Precondizioni di una proposta: blocco del documento, hash e revisione."""
        document = self._require_document()
        block = self.repos.blocks.require(block_id)
        if block.document_id != document.id:
            raise ValidationError("Il blocco appartiene a un altro documento")
        if expected_hash is not None and block_hash(block) != expected_hash:
            raise Conflict("Il blocco è cambiato dopo la proposta")
        if base_revision_id is not None:
            latest = self.repos.revisions.latest(document.id)
            if latest is None or latest.id != base_revision_id:
                raise Conflict("Il documento è cambiato dopo la proposta")
        return block

    def _reading_blocks(self) -> list[Block]:
        if self.document is None:
            return []
        grouped: dict[str, list[Block]] = {}
        for block in self.repos.blocks.list_for_document(self.document.id):
            grouped.setdefault(block.section_id, []).append(block)
        ordered: list[Block] = []
        for entry in self.outline():
            ordered.extend(grouped.get(entry.section.id, []))
        return ordered

    @staticmethod
    def _block_payload(index: int, block: Block) -> dict[str, Any]:
        return {
            "id": block.id,
            "index": index,
            "section_id": block.section_id,
            "type": block.type,
            "text": block.text,
            "hash": block_hash(block),
        }

    def _section_payload(
        self, entry: OutlineEntry, blocks: list[Block], position: int
    ) -> dict[str, Any]:
        section_blocks = [
            block for block in blocks if block.section_id == entry.section.id
        ]
        return {
            "id": entry.section.id,
            "index": position,
            "title": entry.section.title,
            "depth": entry.depth,
            "word_count": sum(len(block.text.split()) for block in section_blocks),
            "block_ids": [block.id for block in section_blocks],
        }

    # --- salvataggio ----------------------------------------------------

    def flush(self) -> None:
        if self.document is not None:
            self.versioning.flush(self.document.id)

    def has_pending(self) -> bool:
        if self.document is None:
            return False
        return self.versioning.has_pending(self.document.id)

    def checkpoint(self, summary: str = "") -> Revision | None:
        if not self.is_open:
            return None
        assert self.project is not None and self.document is not None
        revision = self.versioning.checkpoint(
            self.document.id, summary=summary
        )
        self.brain.reindex_project(self.project.id)
        return revision

    def save_now(self, summary: str = "Salvataggio manuale") -> Revision | None:
        """Flush del testo in sospeso e checkpoint esplicito (Ctrl+S)."""
        if not self.is_open:
            return None
        self.flush()
        return self.checkpoint(summary)

    def export_brain(self, path) -> None:
        if self.project is not None:
            self.brain.write_json(self.project.id, path)

    # --- helper ---------------------------------------------------------

    def _require_document(self) -> Document:
        if self.document is None:
            raise ValidationError("Nessun documento aperto")
        return self.document
