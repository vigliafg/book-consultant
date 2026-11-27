from __future__ import annotations

import json

import pytest

from book_consultant.brain import block_hash
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import ChatResult, Orchestrator, Usage
from book_consultant.repo import ValidationError


class FakeGateway:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def complete(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        return ChatResult(
            text=self.answers.pop(0),
            model="fake/model",
            usage=Usage(prompt_tokens=5, completion_tokens=3, total_tokens=8),
            finish_reason="stop",
        )


def _fixture(tmp_path):
    conn = open_database(tmp_path / "agents.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(block.id, "Testo originale")
    block = state.repos.blocks.require(block.id)
    state.context.focus_block(block.id)
    return conn, state, section, block


def _reply(reply: str = "Fatto.", actions: list[dict] | None = None) -> str:
    return json.dumps(
        {"reply_markdown": reply, "actions": actions or [], "done": True}
    )


def _action(tool: str, **args) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("agent", "label", "allowed"),
    [
        ("ricercatore", "Ricercatore", "editor.context"),
        ("integratore", "Integratore", "proposal.insert"),
        ("rifinitore", "Rifinitore", "proposal.rewrite"),
        ("illustratore", "Illustratore", "proposal.rewrite"),
        ("editore", "Editore", "proposal.section"),
    ],
)
async def test_five_personalities_get_label_brief_and_tools(
    tmp_path, agent, label, allowed
):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(_reply("Pronto."))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent=agent)

        turn = await orchestrator.send(
            session.id,
            "Aiutami",
            editor_context=state.context_payload(),
        )

        assert turn.response.reply_markdown == "Pronto."
        assert turn.session.last_agent == agent
        system = gateway.calls[0]["messages"][0].content
        assert label in system
        assert allowed in system
        assert "Non usare altri tool" in system
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_rifinitore_rewrite_becomes_proposal(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _reply(
                actions=[
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        expected_hash=block_hash(block),
                        text="Testo più chiaro",
                    )
                ]
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="rifinitore")

        turn = await orchestrator.send(
            session.id, "Semplifica", editor_context=state.context_payload()
        )

        assert turn.permission_errors == ()
        assert turn.proposal is not None
        assert turn.proposal.actions[0].tool == "proposal.rewrite"
        assert turn.proposal.stale is False
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_researcher_cannot_rewrite(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _reply(
                "Non dovrei modificare.",
                actions=[
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        text="Modifica non permessa",
                    )
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="ricercatore")

        turn = await orchestrator.send(
            session.id, "Scrivi", editor_context=state.context_payload()
        )

        assert turn.permission_errors
        assert "non può usare proposal.rewrite" in turn.permission_errors[0]
        assert turn.response.actions == ()
        assert turn.proposal is None
        assert turn.response.reply_markdown == "Non dovrei modificare."
        meta = state.repos.sessions.messages(session.id)[-1].meta
        assert meta["attempted_actions"][0]["tool"] == "proposal.rewrite"
        assert meta["proposal"] is None
        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_integrator_insert_targets_section(tmp_path):
    conn, state, section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _reply(
                actions=[
                    _action(
                        "proposal.insert",
                        section_id=section.id,
                        text="Nuovo paragrafo",
                    )
                ]
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="integratore")

        turn = await orchestrator.send(
            session.id, "Aggiungi", editor_context=state.context_payload()
        )

        assert turn.proposal is not None
        assert turn.proposal.target["kind"] == "section"
        assert turn.proposal.target["id"] == section.id
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_agent_changes_after_explicit_handoff(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(_reply("Uno."), _reply("Due."))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="assistente")

        first = await orchestrator.send(
            session.id,
            "Prima",
            agent="editore",
            editor_context=state.context_payload(),
        )
        second = await orchestrator.send(
            session.id, "Seconda", editor_context=state.context_payload()
        )

        assert first.session.last_agent == "editore"
        assert second.session.last_agent == "editore"
        assert "Editore" in gateway.calls[1]["messages"][0].content
    finally:
        conn.close()


def test_unknown_agent_cannot_start_session(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        orchestrator = Orchestrator(state.brain, FakeGateway())
        with pytest.raises(ValidationError, match="Agente sconosciuto"):
            orchestrator.start_session(state.project.id, agent="pirata")
    finally:
        conn.close()
