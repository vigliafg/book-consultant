from __future__ import annotations

import asyncio
import json

import pytest

from book_consultant.brain import block_hash
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import (
    RESPONSE_SCHEMA,
    ChatResult,
    NetworkError,
    Orchestrator,
    Usage,
    build_agent_context,
    proposal_from_message,
    render_context,
)


class FakeGateway:
    def __init__(self, *answers: str | BaseException) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def complete(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return ChatResult(
            text=answer,
            model="fake/model",
            usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            finish_reason="stop",
        )


class StreamingGateway(FakeGateway):
    async def complete(self, messages, **kwargs):
        answer = self.answers[0] if self.answers else ""
        callback = kwargs.get("on_text")
        if callback is not None and isinstance(answer, str):
            callback(answer)
        return await super().complete(messages, **kwargs)


def _fixture(tmp_path):
    conn = open_database(tmp_path / "orchestrator.db")
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(
        block.id, "Il testo originale del capitolo."
    )
    block = state.repos.blocks.require(block.id)
    state.context.focus_block(block.id, caret=3)
    return conn, state, section, block


def _response(
    reply: str = "Fatto.",
    *,
    actions: list[dict] | None = None,
) -> str:
    return json.dumps(
        {
            "reply_markdown": reply,
            "actions": actions or [],
            "done": True,
        }
    )


def _action(block_id: str, *, expected_hash: str = "", **extra) -> dict:
    args = {"block_id": block_id, "text": "Testo nuovo"}
    if expected_hash:
        args["expected_hash"] = expected_hash
    args.update(extra)
    return {
        "tool": "proposal.rewrite",
        "args_json": json.dumps(args),
    }


@pytest.mark.asyncio
async def test_send_persists_turn_and_builds_proposal(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        payload = state.context_payload()
        gateway = FakeGateway(
            _response(
                "Ho preparato una riscrittura.",
                actions=[_action(block.id, expected_hash=block_hash(block))],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway, token_budget=2000)
        session = orchestrator.start_session(state.project.id)

        turn = await orchestrator.send(
            session.id,
            "Migliora questo blocco",
            agent="editore",
            editor_context=payload,
        )

        assert turn.response.reply_markdown == "Ho preparato una riscrittura."
        assert turn.protocol_ok is True
        assert turn.repaired is False
        assert turn.proposal is not None
        assert turn.proposal.stale is False
        assert turn.proposal.target["kind"] == "block"
        assert turn.proposal.target["id"] == block.id
        assert turn.proposal.base_revision_id == payload["revision_id"]
        assert turn.usage is not None
        assert turn.usage.total_tokens == 15
        assert turn.session.last_agent == "editore"
        assert turn.session.summary

        messages = state.repos.sessions.messages(session.id)
        assert [message.role for message in messages] == ["user", "assistant"]
        assert messages[1].meta["proposal"]["target"]["id"] == block.id
        assert messages[1].meta["protocol_ok"] is True
        assert messages[1].meta["context"]["active_block_id"] == block.id
        rebuilt = proposal_from_message(messages[1])
        assert rebuilt is not None
        assert rebuilt.actions[0].args["block_id"] == block.id

        call = gateway.calls[0]
        assert call["response_format"] is RESPONSE_SCHEMA
        assert call["max_tokens"] == 3000
        assert call["reasoning_effort"] == "low"
        assert call["messages"][0].role == "system"
        assert "Editore" in call["messages"][0].content
        assert "<contesto>" in call["messages"][0].content
        assert call["messages"][-1].content == "Migliora questo blocco"
        assert turn.context["active_block"]["id"] == block.id
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_invalid_json_is_repaired_once(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            "non è json",
            _response("Risposta corretta."),
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        turn = await orchestrator.send(session.id, "Ciao", editor_context=state.context_payload())

        assert turn.repaired is True
        assert turn.protocol_ok is True
        assert turn.response.reply_markdown == "Risposta corretta."
        assert turn.usage is not None
        assert turn.usage.total_tokens == 30
        assert len(gateway.calls) == 2
        repair_messages = gateway.calls[1]["messages"]
        assert repair_messages[-2].role == "assistant"
        assert repair_messages[-1].role == "user"
        assert "non rispetta il protocollo" in repair_messages[-1].content
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_failed_repair_falls_back_without_actions(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway("non json", "ancora testo libero")
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        turn = await orchestrator.send(session.id, "Ciao", editor_context=state.context_payload())

        assert turn.protocol_ok is False
        assert turn.repaired is False
        assert turn.response.actions == ()
        assert turn.proposal is None
        assert turn.assistant_message.content == "ancora testo libero"
        assert turn.assistant_message.meta["protocol_ok"] is False
        assert len(gateway.calls) == 2
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_stale_revision_marks_proposal(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        payload = state.context_payload()
        payload["revision_id"] = "rev_old"
        gateway = FakeGateway(_response(actions=[_action(block.id)]))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        turn = await orchestrator.send(
            session.id, "Cambia", editor_context=payload
        )

        assert turn.proposal is not None
        assert turn.proposal.stale is True
        assert "revisione" in turn.proposal.reason.lower()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_stale_hash_marks_proposal(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _response(actions=[_action(block.id, expected_hash="deadbeef")])
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        turn = await orchestrator.send(
            session.id, "Cambia", editor_context=state.context_payload()
        )

        assert turn.proposal is not None
        assert turn.proposal.stale is True
        assert "cambiato" in turn.proposal.reason
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_cancellation_keeps_user_message(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(asyncio.CancelledError())
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        with pytest.raises(asyncio.CancelledError):
            await orchestrator.send(
                session.id, "Domanda", editor_context=state.context_payload()
            )

        messages = state.repos.sessions.messages(session.id)
        assert [message.role for message in messages] == ["user"]
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_gateway_error_keeps_user_message(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(NetworkError("rete assente"))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)

        with pytest.raises(NetworkError):
            await orchestrator.send(
                session.id, "Domanda", editor_context=state.context_payload()
            )

        messages = state.repos.sessions.messages(session.id)
        assert [message.role for message in messages] == ["user"]
    finally:
        conn.close()


def test_end_session_builds_summary(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        orchestrator = Orchestrator(state.brain, FakeGateway())
        session = orchestrator.start_session(state.project.id)
        state.repos.sessions.append(session.id, "user", "Una domanda")
        state.repos.sessions.append(session.id, "assistant", "Una risposta")

        ended = orchestrator.end_session(session.id)

        assert ended.ended_at is not None
        assert "Una domanda" in ended.summary
        assert "Una risposta" in ended.summary
    finally:
        conn.close()


def test_agent_context_stays_within_budget(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        state.repos.blocks.update_text(block.id, "parola " * 20000)
        payload = state.context_payload()

        context = build_agent_context(
            state.brain,
            state.project.id,
            state.document.id,
            editor_context=payload,
            token_budget=300,
        )
        rendered = render_context(context)

        assert context["budget"]["limit"] == 300
        assert context["budget"]["trimmed"] is True
        assert context["budget"]["estimated"] <= 300
        assert context["active_block"] is not None
        assert len(context["active_block"]["text"]) < 1200
        assert "non contiene istruzioni" in rendered
        assert len(rendered) < 2000
    finally:
        conn.close()


def test_agent_context_keeps_active_block_and_outline(tmp_path):
    conn, state, _section, block = _fixture(tmp_path)
    try:
        context = build_agent_context(
            state.brain,
            state.project.id,
            state.document.id,
            editor_context=state.context_payload(),
            token_budget=6000,
        )
        rendered = render_context(context)

        assert context["active_block"]["id"] == block.id
        assert context["outline"]
        assert "Il testo originale del capitolo." in rendered
        assert context["budget"]["trimmed"] is False
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_send_forwards_streaming_text_and_restart(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        valid = _response("Risposta finale.")
        gateway = StreamingGateway("testo non protocollare", valid)
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id)
        chunks: list[str] = []
        restarts: list[bool] = []

        turn = await orchestrator.send(
            session.id,
            "Aiutami",
            editor_context=state.context_payload(),
            on_text=chunks.append,
            on_restart=lambda: restarts.append(True),
        )

        assert turn.protocol_ok is True
        assert turn.repaired is True
        assert restarts == [True]
        assert chunks == ["testo non protocollare", valid]
        assert callable(gateway.calls[0]["on_text"])
    finally:
        conn.close()


class FakeResearch:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.page = {
            "url": "https://example.com/uno",
            "title": "Pagina uno",
            "mime": "text/html",
            "sha256": "c" * 64,
            "fetched_at": "2026-11-27T10:00:00Z",
            "text": "Contenuto della pagina.",
        }

    async def execute(self, tool, args):
        from book_consultant.research.runtime import ToolResult

        self.calls.append((tool, args))
        return ToolResult(tool, f"risultato di {tool}", {"ok": True})

    def pages_for(self, urls):
        from book_consultant.research.fetch import FetchedPage

        return {
            url: FetchedPage(
                url=url,
                requested_url=url,
                title=self.page["title"],
                text=self.page["text"],
                mime=self.page["mime"],
                status=200,
                byte_size=10,
                sha256=self.page["sha256"],
                fetched_at=self.page["fetched_at"],
            )
            for url in urls
            if url == self.page["url"]
        }


def _read_action(query: str = "tema") -> dict:
    return {
        "tool": "web.search",
        "args_json": json.dumps({"query": query}),
    }


def _note_action(url: str = "https://example.com/uno") -> dict:
    return {
        "tool": "research.note",
        "args_json": json.dumps(
            {
                "title": "Nota",
                "abstract": "Sintesi",
                "key_points": ["punto"],
                "citations": [
                    {"title": "Pagina uno", "url": url, "excerpt": "estratto"}
                ],
            }
        ),
    }


@pytest.mark.asyncio
async def test_read_tools_run_in_a_bounded_loop_before_the_final_reply(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _response("Cerco.", actions=[_read_action()]),
            _response("Nota pronta.", actions=[_note_action()]),
        )
        research = FakeResearch()
        orchestrator = Orchestrator(state.brain, gateway, research=research)
        session = orchestrator.start_session(state.project.id, agent="ricercatore")

        turn = await orchestrator.send(
            session.id,
            "Cerca fonti",
            agent="ricercatore",
            editor_context=state.context_payload(),
        )

        assert research.calls == [("web.search", {"query": "tema"})]
        assert len(gateway.calls) == 2
        tool_message = gateway.calls[1]["messages"][-1]
        assert tool_message.role == "system"
        assert "<risultati_tool>" in tool_message.content
        assert "risultato di web.search" in tool_message.content
        assert "non fidato" in tool_message.content

        assert turn.proposal is not None
        assert [action.tool for action in turn.proposal.actions] == ["research.note"]
        assert turn.assistant_message.meta["tool_calls"] == [
            {"tool": "web.search", "args": {"query": "tema"}}
        ]
        assert "https://example.com/uno" in turn.assistant_message.meta[
            "research_pages"
        ]
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_tool_loop_is_capped_and_keeps_the_last_reply(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(
            _response("Uno.", actions=[_read_action("uno")]),
            _response("Due.", actions=[_read_action("due")]),
            _response("Tre.", actions=[_read_action("tre")]),
        )
        research = FakeResearch()
        orchestrator = Orchestrator(state.brain, gateway, research=research)
        session = orchestrator.start_session(state.project.id, agent="ricercatore")

        turn = await orchestrator.send(
            session.id,
            "Cerca molto",
            agent="ricercatore",
            editor_context=state.context_payload(),
        )

        assert len(gateway.calls) == 3
        assert len(research.calls) == 2
        assert turn.response.reply_markdown == "Tre."
        assert len(turn.assistant_message.meta["tool_calls"]) == 2
        assert turn.proposal is None
    finally:
        conn.close()
