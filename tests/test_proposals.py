from __future__ import annotations

import json

import pytest

from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import (
    ProposalStateError,
    ToolError,
    apply_proposal,
    proposal_status,
    reject_proposal,
)
from book_consultant.repo import Conflict


def _fixture(tmp_path):
    conn = open_database(tmp_path / "proposals.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(block.id, "Testo originale")
    block = state.repos.blocks.require(block.id)
    return conn, state, section, block


def _action(tool: str, **args) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args)}


def _message(
    state: EditorState,
    actions: list[dict[str, str]],
    *,
    agent: str = "assistente",
    base: str | None = None,
    target: dict | None = None,
):
    document = state.document
    assert document is not None
    latest = state.repos.revisions.latest(document.id)
    proposal = {
        "actions": actions,
        "target": target or {"kind": "document", "id": document.id},
        "base_revision_id": latest.id if latest else None,
        "stale": False,
        "reason": "",
        "status": "pending",
    }
    if base is not None:
        proposal["base_revision_id"] = base
    session = state.repos.sessions.create(state.project.id, "Test", agent=agent)
    return state.repos.sessions.append(
        session.id,
        "assistant",
        "Proposta di prova",
        agent=agent,
        meta={"proposal": proposal, "agent": agent},
    )


def test_apply_rewrite_creates_checkpoint_and_marks_message(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        before = state.repos.revisions.count(state.document.id)
        message = _message(
            state,
            [_action("proposal.rewrite", block_id=block.id, text="Testo nuovo")],
        )

        result = apply_proposal(state, message.id)

        assert result.changed is True
        assert result.changed_block_ids == (block.id,)
        assert state.repos.blocks.require(block.id).text == "Testo nuovo"
        assert result.revision is not None
        assert result.revision.kind == "checkpoint"
        assert state.repos.revisions.count(state.document.id) == before + 1
        assert proposal_status(result.message) == "applied"
        assert result.message.meta["proposal"]["applied_revision_id"] == result.revision.id
        assert state.repos.sessions.require(message.session_id).last_agent == "assistente"
    finally:
        conn.close()


def test_apply_rewrite_replaces_only_the_selection(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        state.repos.blocks.update_text(block.id, "abcdef")
        message = _message(
            state,
            [
                _action(
                    "proposal.rewrite",
                    block_id=block.id,
                    text="XY",
                    start=2,
                    end=4,
                )
            ],
        )

        apply_proposal(state, message.id)

        assert state.repos.blocks.require(block.id).text == "abXYef"
    finally:
        conn.close()


def test_apply_insert_after_block_keeps_order(tmp_path):
    conn, state, section, block = _fixture(tmp_path)
    try:
        second = state.repos.blocks.create(
            state.document.id, section.id, "paragraph", "Secondo"
        )
        message = _message(
            state,
            [
                _action(
                    "proposal.insert",
                    section_id=section.id,
                    after_block_id=block.id,
                    type="table",
                    text="| a | b |",
                    attrs={"columns": 2},
                )
            ],
            agent="integratore",
        )

        result = apply_proposal(state, message.id)

        blocks = state.repos.blocks.list_for_section(section.id)
        assert [item.text for item in blocks] == [
            "Testo originale",
            "| a | b |",
            "Secondo",
        ]
        inserted = state.repos.blocks.require(result.changed_block_ids[0])
        assert inserted.type == "table"
        assert inserted.attrs == {"columns": 2}
        assert second.id in [item.id for item in blocks]
    finally:
        conn.close()


def test_apply_delete_is_logical(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [_action("proposal.delete", block_id=block.id)],
        )

        result = apply_proposal(state, message.id)

        assert result.changed_block_ids == (block.id,)
        assert state.repos.blocks.get(block.id) is None
        deleted = state.repos.blocks.get(block.id, include_deleted=True)
        assert deleted is not None and deleted.deleted is True
    finally:
        conn.close()


def test_apply_section_rename_and_create(tmp_path):
    conn, state, section, _block = _fixture(tmp_path)
    try:
        rename = _message(
            state,
            [
                _action(
                    "proposal.section",
                    section_id=section.id,
                    title="Capitolo rinominato",
                )
            ],
        )
        apply_proposal(state, rename.id)
        assert state.repos.sections.require(section.id).title == "Capitolo rinominato"

        create = _message(
            state,
            [_action("proposal.section", title="Nuova sezione")],
        )
        result = apply_proposal(state, create.id)

        assert len(result.changed_section_ids) == 1
        created = state.repos.sections.require(result.changed_section_ids[0])
        assert created.title == "Nuova sezione"
        assert created.parent_id is None
    finally:
        conn.close()


def test_reject_marks_message_without_touching_text(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        before = state.repos.revisions.count(state.document.id)
        message = _message(
            state,
            [_action("proposal.rewrite", block_id=block.id, text="Mai applicato")],
        )

        rejected = reject_proposal(state, message.id, reason="Non mi piace")

        assert proposal_status(rejected) == "rejected"
        assert rejected.meta["proposal"]["reason"] == "Non mi piace"
        assert state.repos.blocks.require(block.id).text == "Testo originale"
        assert state.repos.revisions.count(state.document.id) == before
        assert reject_proposal(state, message.id) == rejected
    finally:
        conn.close()


def test_apply_twice_is_rejected(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [_action("proposal.rewrite", block_id=block.id, text="Nuovo")],
        )
        apply_proposal(state, message.id)

        with pytest.raises(ProposalStateError, match="già applied"):
            apply_proposal(state, message.id)
    finally:
        conn.close()


def test_stale_hash_blocks_application(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [
                _action(
                    "proposal.rewrite",
                    block_id=block.id,
                    text="Nuovo",
                    expected_hash="hash-vecchio",
                )
            ],
        )

        with pytest.raises(Conflict):
            apply_proposal(state, message.id)

        assert state.repos.blocks.require(block.id).text == "Testo originale"
        assert proposal_status(state.repos.sessions.require_message(message.id)) == "pending"
    finally:
        conn.close()


def test_new_revision_blocks_application(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [_action("proposal.rewrite", block_id=block.id, text="Nuovo")],
        )
        state.checkpoint("Modifica successiva")

        with pytest.raises(Conflict, match="cambiato"):
            apply_proposal(state, message.id)

        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


def test_malformed_args_do_not_apply(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [{"tool": "proposal.rewrite", "args_json": "{}"}],
        )

        with pytest.raises(ToolError, match="block_id"):
            apply_proposal(state, message.id)

        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


def test_disallowed_tool_is_blocked_at_application(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [_action("proposal.rewrite", block_id=block.id, text="Nuovo")],
            agent="ricercatore",
        )

        with pytest.raises(ToolError, match="non può usare"):
            apply_proposal(state, message.id)

        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


def test_unknown_tool_is_blocked(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        message = _message(
            state,
            [{"tool": "shell.run", "args_json": "{}"}],
        )

        with pytest.raises(ToolError, match="Tool sconosciuto"):
            apply_proposal(state, message.id)
    finally:
        conn.close()
