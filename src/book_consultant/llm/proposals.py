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
from ..models import Message, Revision, Section
from ..repo import Conflict, ValidationError
from ..repo.blocks import BLOCK_TYPES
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

    @property
    def changed(self) -> bool:
        return bool(self.changed_block_ids or self.changed_section_ids)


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
    for action in actions:
        if not TOOLS[action.tool].mutating:
            continue
        if action.tool == "proposal.rewrite":
            block_id = _apply_rewrite(editor, action)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.insert":
            block_id = _apply_insert(editor, action)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.delete":
            block_id = _apply_delete(editor, action)
            changed_blocks.append(block_id)
        elif action.tool == "proposal.section":
            section_id = _apply_section(editor, action)
            changed_sections.append(section_id)

    mutating = any(TOOLS[action.tool].mutating for action in actions)
    revision = None
    if mutating:
        tools = ", ".join(dict.fromkeys(action.tool for action in actions))
        revision = editor.checkpoint(f"Proposta applicata: {tools}")

    updated = _mark(
        editor,
        message,
        "applied",
        applied_revision_id=revision.id if revision else None,
        applied_at=now_iso_us(),
        actor=actor,
    )
    return ApplyResult(
        message=updated,
        revision=revision,
        changed_block_ids=tuple(dict.fromkeys(changed_blocks)),
        changed_section_ids=tuple(dict.fromkeys(changed_sections)),
        actions=actions,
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


def _apply_insert(editor: EditorState, action: Action) -> str:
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
    after_id = action.args.get("after_block_id")
    if isinstance(after_id, str) and after_id:
        after = editor.repos.blocks.require(after_id)
        editor.repos.blocks.move(
            block.id, section_id, after.order_index + 1
        )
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
