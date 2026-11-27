"""Applicazione e rifiuto delle proposte, sempre con precondizioni.

Lo stato vive in ``messages.meta_json`` (nessuna tabella dedicata). Applicare
significa: verificare revisione e hash, eseguire i tool permessi, creare un
checkpoint e segnare la proposta come ``applied``. In caso di conflitto non
si applica nulla e la proposta resta ``pending``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..db.schema import now_iso_us
from ..editor import EditorState
from ..models import Block, Document, Message, Revision, Section
from ..repo import Conflict, ValidationError
from ..repo.blocks import BLOCK_TYPES
from ..research.notes import Citation, NoteError, ResearchNote, note_from_action
from ..research.pdf_pages import extract_page
from ..research.safety import normalize_url
from .orchestrator import Proposal, proposal_from_message
from .protocol import Action
from .tools import (
    TOOLS,
    ToolError,
    check_permissions,
    validate_action,
    validate_agent,
)


class ProposalError(ValueError):
    """Proposta assente, già usata o non applicabile."""


class ProposalStateError(ProposalError):
    """La proposta non è più nello stato ``pending``."""


@dataclass(frozen=True)
class ApplyResult:
    message: Message
    revision: Revision | None
    changed_block_ids: tuple[str, ...]
    changed_section_ids: tuple[str, ...]
    actions: tuple[Action, ...]
    changed_source_ids: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(
            self.changed_block_ids
            or self.changed_section_ids
            or self.changed_source_ids
        )


DOCUMENT_TOOLS = frozenset(
    {
        "proposal.rewrite",
        "proposal.insert",
        "proposal.delete",
        "proposal.section",
        "proposal.table",
        "proposal.diagram",
        "proposal.image",
        "proposal.outline",
    }
)


def apply_proposal(
    editor: EditorState,
    message_id: str,
    *,
    actor: str = "user",
) -> ApplyResult:
    message = editor.repos.sessions.require_message(message_id)
    proposal = proposal_from_message(message)
    if proposal is None:
        raise ProposalError("Il messaggio non contiene una proposta")
    if proposal.status != "pending":
        raise ProposalStateError(
            f"La proposta è già {proposal.status}: non può essere applicata"
        )
    document = editor.document
    if document is None:
        raise ValidationError("Nessun documento aperto")
    actions = proposal.actions
    if not actions:
        raise ProposalError("La proposta non contiene azioni")

    _prevalidate(editor, proposal, actions)
    agent = validate_agent(str(message.meta.get("agent") or "assistente"))
    permission_errors = check_permissions(
        agent, [action.tool for action in actions]
    )
    if permission_errors:
        raise ToolError("; ".join(permission_errors))

    changed_blocks: list[str] = []
    changed_sections: list[str] = []
    changed_sources: list[str] = []
    anchors: dict[str, str] = {}
    for action in actions:
        if not TOOLS[action.tool].mutating:
            continue
        if action.tool == "proposal.rewrite":
            block_id = _apply_rewrite(editor, action)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.insert":
            block_id = _apply_insert(editor, action, anchors)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.delete":
            block_id = _apply_delete(editor, action)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.section":
            section_id = _apply_section(editor, action)
            changed_sections.append(section_id)
        elif action.tool == "proposal.table":
            block_id = _apply_table(editor, action, anchors)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.diagram":
            block_id = _apply_diagram(editor, action, anchors)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.image":
            block_id = _apply_image(editor, action, anchors)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.outline":
            changed_sections.extend(_apply_outline(editor, action))
        elif action.tool == "research.note":
            changed_sources.extend(_apply_research_note(editor, message, action))

    document_mutating = any(
        action.tool in DOCUMENT_TOOLS for action in actions
    )
    revision = None
    if document_mutating:
        tools = ", ".join(dict.fromkeys(action.tool for action in actions))
        revision = editor.checkpoint(f"Proposta applicata: {tools}")

    updated = _mark(
        editor,
        message,
        "applied",
        applied_revision_id=revision.id if revision else None,
        applied_at=now_iso_us(),
        actor=actor,
        created_source_ids=list(dict.fromkeys(changed_sources)),
    )
    return ApplyResult(
        message=updated,
        revision=revision,
        changed_block_ids=tuple(dict.fromkeys(changed_blocks)),
        changed_section_ids=tuple(dict.fromkeys(changed_sections)),
        actions=actions,
        changed_source_ids=tuple(dict.fromkeys(changed_sources)),
    )


def reject_proposal(
    editor: EditorState,
    message_id: str,
    *,
    reason: str = "",
    actor: str = "user",
) -> Message:
    message = editor.repos.sessions.require_message(message_id)
    proposal = proposal_from_message(message)
    if proposal is None:
        raise ProposalError("Il messaggio non contiene una proposta")
    if proposal.status == "applied":
        raise ProposalStateError("Una proposta applicata non può essere rifiutata")
    if proposal.status == "rejected":
        return message
    return _mark(
        editor,
        message,
        "rejected",
        rejected_at=now_iso_us(),
        reason=reason,
        actor=actor,
    )


def proposal_status(message: Message) -> str:
    proposal = proposal_from_message(message)
    return proposal.status if proposal is not None else ""


# --- precondizioni -------------------------------------------------------


def _prevalidate(
    editor: EditorState,
    proposal: Proposal,
    actions: tuple[Action, ...],
) -> None:
    document = editor.document
    assert document is not None
    latest = editor.repos.revisions.latest(document.id)
    latest_id = latest.id if latest is not None else None
    if proposal.base_revision_id is not None and latest_id != proposal.base_revision_id:
        raise Conflict("Il documento è cambiato dopo la proposta")
    for action in actions:
        validate_action(action.tool, action.args)
        claimed = action.args.get("base_revision")
        if isinstance(claimed, str) and claimed and claimed != latest_id:
            raise Conflict("La revisione indicata nella proposta non è più attuale")
        spec = TOOLS[action.tool]
        if not spec.mutating:
            continue
        if action.tool in {"proposal.rewrite", "proposal.delete"}:
            block = editor.check_target(
                str(action.args["block_id"]),
                expected_hash=_optional(action.args.get("expected_hash")),
                base_revision_id=proposal.base_revision_id,
            )
            if action.tool == "proposal.rewrite":
                _rewrite_text(block.text, action.args)
        elif action.tool == "proposal.insert":
            section = editor.repos.sections.require(
                str(action.args["section_id"])
            )
            if section.document_id != document.id:
                raise ValidationError("La sezione appartiene a un altro documento")
            block_type = str(action.args.get("type") or "paragraph")
            if block_type not in BLOCK_TYPES:
                raise ToolError(f"Tipo di blocco non valido: {block_type}")
            after_id = action.args.get("after_block_id")
            if isinstance(after_id, str) and after_id:
                after = editor.repos.blocks.require(after_id)
                if after.document_id != document.id:
                    raise ValidationError("Il blocco appartiene a un altro documento")
                if after.section_id != section.id:
                    raise ToolError(
                        "after_block_id deve appartenere alla stessa sezione"
                    )
        elif action.tool == "proposal.section":
            section_id = action.args.get("section_id")
            if isinstance(section_id, str) and section_id:
                section = editor.repos.sections.require(section_id)
                if section.document_id != document.id:
                    raise ValidationError(
                        "La sezione appartiene a un altro documento"
                    )
            parent_id = action.args.get("parent_id")
            if isinstance(parent_id, str) and parent_id:
                parent = editor.repos.sections.require(parent_id)
                if parent.document_id != document.id:
                    raise ValidationError(
                        "La sezione padre appartiene a un altro documento"
                    )
        elif action.tool in {
            "proposal.table",
            "proposal.diagram",
            "proposal.image",
        }:
            _prevalidate_media(editor, action, document)
        elif action.tool == "proposal.outline":
            _prevalidate_outline(editor, action, document)
        elif action.tool == "research.note":
            _prevalidate_research_note(editor, action)


# --- precondizioni dei tool avanzati ------------------------------------


def _prevalidate_media(
    editor: EditorState, action: Action, document: Document
) -> None:
    section = editor.repos.sections.require(str(action.args["section_id"]))
    if section.document_id != document.id:
        raise ValidationError("La sezione appartiene a un altro documento")
    replace_id = action.args.get("replace_block_id")
    if isinstance(replace_id, str) and replace_id:
        block = editor.check_target(
            replace_id,
            expected_hash=_optional(action.args.get("expected_hash")),
        )
        if block.section_id != section.id:
            raise ToolError(
                "Il blocco da sostituire non appartiene alla sezione indicata"
            )
    after_id = action.args.get("after_block_id")
    if isinstance(after_id, str) and after_id:
        after = editor.repos.blocks.require(after_id)
        if after.document_id != document.id:
            raise ValidationError("Il blocco appartiene a un altro documento")
        if after.section_id != section.id:
            raise ToolError(
                "after_block_id deve appartenere alla stessa sezione"
            )


def _prevalidate_research_note(editor: EditorState, action: Action) -> None:
    try:
        note = note_from_action(dict(action.args))
        note.validate()
    except NoteError as exc:
        raise ToolError(str(exc)) from exc
    document = editor.document
    assert document is not None
    for citation in note.citations:
        if not citation.source_id:
            continue
        source = editor.repos.sources.get(citation.source_id)
        if source is None or source.project_id != document.project_id:
            raise ToolError(f"Fonte sconosciuta: {citation.source_id}")


def _prevalidate_outline(
    editor: EditorState, action: Action, document: Document
) -> None:
    temp_ids: set[str] = set()
    planned: dict[str, str | None] = {}

    def current_parent(section_id: str) -> str | None:
        if section_id in planned:
            return planned[section_id]
        section = editor.repos.sections.get(section_id)
        return section.parent_id if section is not None else None

    def creates_cycle(section_id: str, parent_id: str) -> bool:
        current: str | None = parent_id
        guard = 0
        while current is not None and guard < 100:
            if current == section_id:
                return True
            current = current_parent(current)
            guard += 1
        return False

    for item in action.args.get("sections") or []:
        section_id = item.get("section_id")
        existing = None
        if isinstance(section_id, str) and section_id:
            existing = editor.repos.sections.get(section_id)
            if existing is not None:
                if existing.document_id != document.id:
                    raise ValidationError(
                        "La sezione appartiene a un altro documento"
                    )
            else:
                temp_ids.add(section_id)

        parent_raw = item.get("parent_id")
        parent_id = parent_raw if isinstance(parent_raw, str) and parent_raw else None
        if parent_id is not None:
            parent = editor.repos.sections.get(parent_id)
            if parent is not None:
                if parent.document_id != document.id:
                    raise ValidationError(
                        "La sezione padre appartiene a un altro documento"
                    )
            elif parent_id not in temp_ids:
                raise ToolError(f"parent_id sconosciuto: {parent_id}")
            if existing is not None:
                if parent_id == section_id:
                    raise ToolError(
                        "Una sezione non può essere figlia di se stessa"
                    )
                if creates_cycle(section_id, parent_id):
                    raise ToolError(
                        "Una sezione non può essere spostata dentro la "
                        "propria discendenza"
                    )

        if isinstance(section_id, str) and section_id:
            if existing is not None:
                planned[section_id] = (
                    parent_id if parent_id is not None else current_parent(
                        section_id
                    )
                )
            else:
                planned[section_id] = parent_id

        after_raw = item.get("after_section_id")
        after_id = after_raw if isinstance(after_raw, str) and after_raw else None
        if after_id is None:
            continue
        after = editor.repos.sections.get(after_id)
        if isinstance(parent_id, str) and parent_id:
            effective_parent: str | None = parent_id
        elif existing is not None:
            effective_parent = current_parent(section_id)
        else:
            effective_parent = parent_id
        if after is not None:
            if after.document_id != document.id:
                raise ValidationError(
                    "La sezione dopo cui spostare appartiene a un altro "
                    "documento"
                )
            if current_parent(after_id) != effective_parent:
                raise ToolError(
                    "after_section_id deve appartenere allo stesso genitore"
                )
        elif after_id in temp_ids:
            if current_parent(after_id) != effective_parent:
                raise ToolError(
                    "after_section_id deve appartenere allo stesso genitore"
                )
        else:
            raise ToolError(f"after_section_id sconosciuto: {after_id}")


# --- applicazione dei singoli tool ---------------------------------------


def _apply_rewrite(editor: EditorState, action: Action) -> str:
    block_id = str(action.args["block_id"])
    block = editor.repos.blocks.require(block_id)
    new_text = _rewrite_text(block.text, action.args)
    editor.set_block_text(block_id, new_text)
    editor.flush()
    return block_id


def _rewrite_text(current: str, args: dict[str, Any]) -> str:
    start = args.get("start")
    end = args.get("end")
    if start is None and end is None:
        return str(args["text"])
    if start is None or end is None:
        raise ToolError("start e end devono essere indicati insieme")
    first = int(start)
    second = int(end)
    if second < first:
        raise ToolError("end precede start")
    if second > len(current):
        raise ToolError("La selezione supera la lunghezza del blocco")
    return current[:first] + str(args["text"]) + current[second:]


def _apply_insert(
    editor: EditorState, action: Action, anchors: dict[str, str]
) -> str:
    document = editor.document
    assert document is not None
    section_id = str(action.args["section_id"])
    block_type = str(action.args.get("type") or "paragraph")
    attrs = action.args.get("attrs")
    block = editor.repos.blocks.create(
        document.id,
        section_id,
        block_type,
        str(action.args["text"]),
        attrs if isinstance(attrs, dict) else None,
    )
    _place_after_anchor(editor, block, action, anchors)
    return block.id


def _apply_delete(editor: EditorState, action: Action) -> str:
    block_id = str(action.args["block_id"])
    editor.repos.blocks.soft_delete(block_id)
    return block_id


def _apply_section(editor: EditorState, action: Action) -> str:
    document = editor.document
    assert document is not None
    section_id = action.args.get("section_id")
    if isinstance(section_id, str) and section_id:
        section: Section = editor.repos.sections.update_title(
            section_id, str(action.args["title"])
        )
        return section.id
    parent_id = action.args.get("parent_id")
    section = editor.repos.sections.create(
        document.id,
        str(action.args["title"]),
        parent_id if isinstance(parent_id, str) and parent_id else None,
    )
    return section.id


def _apply_table(
    editor: EditorState, action: Action, anchors: dict[str, str]
) -> str:
    columns = [str(value) for value in action.args["columns"]]
    rows = [[str(cell) for cell in row] for row in action.args["rows"]]
    attrs = {
        "columns": columns,
        "rows": rows,
        "caption": str(action.args.get("caption") or ""),
        "format": "markdown",
    }
    return _place_media_block(
        editor,
        action,
        anchors,
        block_type="table",
        text=_table_markdown(columns, rows),
        attrs=attrs,
    )


def _apply_diagram(
    editor: EditorState, action: Action, anchors: dict[str, str]
) -> str:
    attrs = {
        "engine": "mermaid",
        "title": str(action.args["title"]),
        "caption": str(action.args.get("caption") or ""),
        "render_status": "pending",
    }
    return _place_media_block(
        editor,
        action,
        anchors,
        block_type="diagram",
        text=str(action.args["source"]),
        attrs=attrs,
    )


def _apply_image(
    editor: EditorState, action: Action, anchors: dict[str, str]
) -> str:
    alt = str(action.args["alt"])
    attrs = {
        "role": "figure",
        "prompt": str(action.args["prompt"]),
        "alt": alt,
        "caption": str(action.args.get("caption") or ""),
        "aspect_ratio": str(action.args.get("aspect_ratio") or "1:1"),
        "status": "requested",
    }
    return _place_media_block(
        editor,
        action,
        anchors,
        block_type="image",
        text=alt,
        attrs=attrs,
    )


def _place_media_block(
    editor: EditorState,
    action: Action,
    anchors: dict[str, str],
    *,
    block_type: str,
    text: str,
    attrs: dict[str, Any],
) -> str:
    document = editor.document
    assert document is not None
    section_id = str(action.args["section_id"])
    replace_id = action.args.get("replace_block_id")
    if isinstance(replace_id, str) and replace_id:
        block = editor.repos.blocks.update_content(
            replace_id, type=block_type, text=text, attrs=attrs
        )
        return block.id
    block = editor.repos.blocks.create(
        document.id, section_id, block_type, text, attrs
    )
    _place_after_anchor(editor, block, action, anchors)
    return block.id


def _place_after_anchor(
    editor: EditorState,
    block: Block,
    action: Action,
    anchors: dict[str, str],
) -> None:
    """Inserisce dopo l'ancora, mantenendo l'ordine delle azioni correlate."""
    requested = action.args.get("after_block_id")
    if not (isinstance(requested, str) and requested):
        return
    anchor_id = anchors.get(requested, requested)
    anchor = editor.repos.blocks.require(anchor_id)
    editor.repos.blocks.move(block.id, block.section_id, anchor.order_index + 1)
    for key, value in list(anchors.items()):
        if value == anchor_id:
            anchors[key] = block.id
    anchors[requested] = block.id


def _apply_outline(editor: EditorState, action: Action) -> tuple[str, ...]:
    document = editor.document
    assert document is not None
    changed: list[str] = []
    temp_map: dict[str, str] = {}
    for item in action.args["sections"]:
        title = str(item["title"])
        raw_section_id = item.get("section_id")
        parent_id = _resolve_reference(item.get("parent_id"), temp_map)
        after_id = _resolve_reference(item.get("after_section_id"), temp_map)
        existing = (
            editor.repos.sections.get(raw_section_id)
            if isinstance(raw_section_id, str) and raw_section_id
            else None
        )
        if existing is not None:
            section = existing
            if section.title != title:
                editor.repos.sections.update_title(section.id, title)
            target_parent = (
                parent_id if parent_id is not None else section.parent_id
            )
            if parent_id is not None or after_id is not None:
                position = _outline_position(
                    editor, target_parent, after_id, section.id
                )
                editor.repos.sections.move(section.id, target_parent, position)
            changed.append(section.id)
            continue
        section = editor.repos.sections.create(document.id, title, parent_id)
        if isinstance(raw_section_id, str) and raw_section_id:
            temp_map[raw_section_id] = section.id
        if after_id is not None:
            section_after = _resolve_reference(after_id, temp_map)
            position = _outline_position(
                editor, parent_id, section_after, section.id
            )
            editor.repos.sections.move(section.id, parent_id, position)
        changed.append(section.id)
    return tuple(dict.fromkeys(changed))


def _apply_research_note(
    editor: EditorState, message: Message, action: Action
) -> list[str]:
    """Crea la nota e archivia le fonti citate, solo ora che è approvata."""
    document = editor.document
    assert document is not None
    project_id = document.project_id
    note = note_from_action(
        dict(action.args), model=str(message.meta.get("model") or "")
    )
    pages = _archived_pages(message.meta)
    existing = editor.repos.sources.list_for_project(project_id)
    by_url = {
        normalize_url(str(source.metadata.get("url"))): source
        for source in existing
        if source.metadata.get("url")
    }
    by_sha = {
        source.sha256: source for source in existing if source.sha256
    }
    created: list[str] = []
    resolved: list[Citation] = []
    for citation in note.citations:
        source_id = citation.source_id
        accessed = citation.accessed_at
        title = citation.title
        if not source_id and citation.url:
            key = normalize_url(citation.url)
            page = pages.get(key) or _page_by_url(pages, citation.url)
            source = by_url.get(key)
            if source is None and page is not None:
                source = by_sha.get(str(page.get("sha256") or ""))
            if source is None and page is None:
                raise ToolError(
                    f"La citazione {citation.url} non è stata letta in questo "
                    "turno: apri la pagina prima di citarla"
                )
            if source is None:
                source = editor.repos.sources.create(
                    project_id,
                    "web",
                    title or str(page.get("title") or "") or citation.url,
                    sha256=str(page.get("sha256") or "") or None,
                    mime=str(page.get("mime") or "text/html"),
                    status="ready",
                    extracted_text=str(page.get("text") or ""),
                    metadata={
                        "url": page.get("url") if page else citation.url,
                        "title": title or str(page.get("title") or ""),
                        "accessed_at": (
                            page.get("fetched_at") if page else citation.accessed_at
                        ),
                        "archived": True,
                    },
                )
                created.append(source.id)
                by_url[key] = source
                if source.sha256:
                    by_sha[source.sha256] = source
            source_id = source.id
            title = title or source.title
            accessed = accessed or str(
                (page or {}).get("fetched_at")
                or source.metadata.get("accessed_at")
                or ""
            )
            if not citation.excerpt and page is not None:
                page_text = str(page.get("text") or "")
                page_body = (
                    extract_page(page_text, citation.page)
                    if citation.page is not None
                    else None
                )
                excerpt = (page_body or page_text).strip()[:240]
                citation = Citation(
                    title=title,
                    url=citation.url,
                    source_id=source_id,
                    page=citation.page,
                    excerpt=excerpt,
                    accessed_at=accessed,
                )
        elif source_id:
            source = editor.repos.sources.get(source_id)
            title = title or (source.title if source else "")
            if source is not None and not citation.excerpt:
                body = extract_page(source.extracted_text or "", citation.page or 0)
                if body:
                    citation = Citation(
                        title=title,
                        url=citation.url,
                        source_id=source_id,
                        page=citation.page,
                        excerpt=body.strip()[:240],
                        accessed_at=accessed,
                    )
        resolved.append(
            Citation(
                title=title,
                url=citation.url,
                source_id=source_id,
                page=citation.page,
                excerpt=citation.excerpt,
                accessed_at=accessed,
            )
        )
    final = ResearchNote(
        title=note.title,
        abstract=note.abstract,
        key_points=note.key_points,
        citations=tuple(resolved),
        query=note.query,
        model=note.model,
    )
    note_source = editor.repos.sources.create(
        project_id,
        "research",
        final.title,
        mime="text/markdown",
        status="ready",
        extracted_text=final.markdown(),
        metadata=final.metadata(),
    )
    created.append(note_source.id)
    for source_id in created:
        editor.brain.index_source(source_id)
    return created


def _archived_pages(meta: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = meta.get("research_pages")
    if not isinstance(raw, dict):
        return {}
    pages: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        pages[str(key)] = value
        url = value.get("url")
        if isinstance(url, str) and url:
            pages[normalize_url(url)] = value
    return pages


def _page_by_url(
    pages: dict[str, dict[str, Any]], url: str
) -> dict[str, Any] | None:
    key = normalize_url(url)
    if key in pages:
        return pages[key]
    for page in pages.values():
        candidate = page.get("url")
        if isinstance(candidate, str) and normalize_url(candidate) == key:
            return page
    return None


def _resolve_reference(
    value: Any, temp_map: dict[str, str]
) -> str | None:
    if not (isinstance(value, str) and value):
        return None
    return temp_map.get(value, value)


def _outline_position(
    editor: EditorState,
    parent_id: str | None,
    after_id: Any,
    moving_id: str,
) -> int:
    document = editor.document
    assert document is not None
    siblings = [
        section.id
        for section in editor.repos.sections.children(document.id, parent_id)
        if section.id != moving_id
    ]
    if isinstance(after_id, str) and after_id in siblings:
        return siblings.index(after_id) + 1
    return len(siblings)


def _table_markdown(columns: list[str], rows: list[list[str]]) -> str:
    header = "| " + " | ".join(_table_cell(value) for value in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join(_table_cell(value) for value in row) + " |"
        for row in rows
    ]
    return "\n".join([header, separator, *body])


def _table_cell(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


# --- stato ---------------------------------------------------------------


def _mark(
    editor: EditorState,
    message: Message,
    status: str,
    **extra: Any,
) -> Message:
    meta = dict(message.meta)
    raw = meta.get("proposal")
    proposal: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    proposal["status"] = status
    proposal.update(extra)
    meta["proposal"] = proposal
    return editor.repos.sessions.update_message_meta(message.id, meta)


def _optional(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


__all__ = [
    "ApplyResult",
    "ProposalError",
    "ProposalStateError",
    "apply_proposal",
    "proposal_status",
    "reject_proposal",
]
