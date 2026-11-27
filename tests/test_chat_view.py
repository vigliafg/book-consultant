from __future__ import annotations

import json
from types import SimpleNamespace

import flet as ft
import pytest

from book_consultant.brain import block_hash
from book_consultant.config import STANDARD_MODEL, Settings
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import ChatResult, Orchestrator, Usage, proposal_status
from book_consultant.ui.chat import ChatPanel


class FakePage:
    def __init__(self) -> None:
        self.updates = 0
        self.dialogs: list[ft.Control] = []
        self.tasks: list[object] = []

    def update(self, control: ft.Control | None = None) -> None:
        self.updates += 1

    def show_dialog(self, dialog: ft.Control) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        self.dialogs.clear()

    def run_task(self, handler, *args, **kwargs):
        coroutine = handler(*args, **kwargs)
        coroutine.close()
        self.tasks.append(handler)
        return None


class FakeEditorView:
    def __init__(self, state: EditorState) -> None:
        self.state = state
        self.refreshes = 0

    def refresh(self, **kwargs) -> None:
        self.refreshes += 1


class FakeGateway:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def complete(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        answer = self.answers.pop(0)
        callback = kwargs.get("on_text")
        if callback is not None:
            for index in range(0, len(answer), 13):
                callback(answer[index : index + 13])
        return ChatResult(
            text=answer,
            model="fake/model",
            usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            finish_reason="stop",
        )


def _fixture(tmp_path, name="chat.db"):
    conn = open_database(tmp_path / name)
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(block.id, "Testo originale")
    block = state.repos.blocks.require(block.id)
    state.context.focus_block(block.id)
    return conn, state, section, block


def _panel(state, gateway, *, settings=None):
    page = FakePage()
    view = FakeEditorView(state)
    panel = ChatPanel(
        page,
        view,
        settings or Settings(),
        orchestrator_factory=lambda item: Orchestrator(item.brain, gateway),
    )
    panel.mount()
    return panel, page, view


def _reply(reply: str, actions: list[dict] | None = None) -> str:
    return json.dumps(
        {"reply_markdown": reply, "actions": actions or [], "done": True}
    )


def _action(tool: str, **args) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args)}


def _walk(control):
    yield control
    for attribute in ("content", "title"):
        value = getattr(control, attribute, None)
        if isinstance(value, ft.Control):
            yield from _walk(value)
    for child in getattr(control, "controls", None) or []:
        yield from _walk(child)
    for child in getattr(control, "actions", None) or []:
        yield from _walk(child)


def _texts(control) -> list[str]:
    values: list[str] = []
    for item in _walk(control):
        value = getattr(item, "value", None)
        if isinstance(value, str):
            values.append(value)
    return values


def _markdowns(control) -> list[ft.Markdown]:
    return [item for item in _walk(control) if isinstance(item, ft.Markdown)]


def _button_labels(control) -> list[str]:
    labels: list[str] = []
    for item in _walk(control):
        if isinstance(item, (ft.TextButton, ft.Button, ft.OutlinedButton)):
            value = getattr(item, "content", None)
            labels.append(value if isinstance(value, str) else "")
    return labels


def test_chat_without_project_shows_hint_and_disables_composer(tmp_path):
    conn = open_database(tmp_path / "empty.db")
    try:
        state = EditorState(conn)
        panel, _page, _view = _panel(state, FakeGateway())

        control = panel.build()

        fields = [item for item in _walk(control) if isinstance(item, ft.TextField)]
        assert fields
        assert fields[0].disabled is True
        assert any("Apri o crea un progetto" in item for item in _texts(control))
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_submit_streams_persists_and_titles_session(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        gateway = FakeGateway(_reply("Ciao **mondo**."))
        panel, page, _view = _panel(state, gateway)

        turn = await panel.submit("  Ciao  ")

        assert turn is not None
        assert len(panel.messages) == 2
        assert panel.messages[0].content == "Ciao"
        assert panel.messages[1].content == "Ciao **mondo**."
        assert panel.session is not None
        assert panel.session.title == "Ciao"
        assert any(
            item.value == "Ciao **mondo**." for item in _markdowns(panel.build())
        )
        assert page.updates > 0
        assert panel._session_dropdown.options
        assert panel._session_dropdown.value == panel.session.id
    finally:
        conn.close()


def test_streaming_callback_updates_the_partial_bubble(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        panel, _page, _view = _panel(state, FakeGateway())
        panel._stream_markdown = ft.Markdown("")
        panel._stream_status = ft.Text("Risposta in arrivo…")

        panel._on_stream_text('{"reply_markdown": "Ciao ')
        panel._on_stream_text("mondo")

        assert panel._stream_markdown.value == "Ciao mondo"
        assert panel._stream_status.value == "Sto scrivendo…"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_proposal_card_applies_from_the_chat(tmp_path):
    conn, state, _section, block = _fixture(tmp_path, "apply.db")
    try:
        gateway = FakeGateway(
            _reply(
                "Propongo una riscrittura.",
                actions=[
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        expected_hash=block_hash(block),
                        text="Testo rivisto",
                    )
                ],
            )
        )
        panel, _page, view = _panel(state, gateway)

        turn = await panel.submit("Riscrivi")

        assert turn is not None
        labels = _button_labels(panel.build())
        assert "Applica" in labels
        assert "Modifica" in labels
        panel._edit_proposal(turn.assistant_message.id)
        assert panel._composer.value.startswith("Modifica la proposta")
        panel._apply(turn.assistant_message.id)

        assert state.repos.blocks.require(block.id).text == "Testo rivisto"
        assert view.refreshes >= 1
        assert proposal_status(panel.messages[-1]) == "applied"
        assert "Applica" not in _button_labels(panel.build())
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_agent_selection_reaches_the_system_prompt(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "agent.db")
    try:
        gateway = FakeGateway(_reply("Fatto."))
        panel, _page, _view = _panel(state, gateway)
        panel._on_agent_selected(
            SimpleNamespace(control=SimpleNamespace(value="illustratore"))
        )

        await panel.submit("Prepara una tabella")

        system = gateway.calls[0]["messages"][0].content
        assert "Sei Illustratore" in system
        assert panel.agent == "illustratore"
        assert panel.session is not None
        assert panel.session.last_agent == "illustratore"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_new_session_and_history_switch_between_conversations(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "sessions.db")
    try:
        gateway = FakeGateway(_reply("Uno."), _reply("Due."))
        panel, page, _view = _panel(state, gateway)

        await panel.submit("Prima")
        first = panel.session
        assert first is not None
        panel.new_session()
        await panel.submit("Seconda")
        assert panel.session is not None
        assert panel.session.id != first.id

        panel.load_session(first.id)

        assert [item.content for item in panel.messages] == ["Prima", "Uno."]
        panel._on_history()
        assert page.dialogs
        tiles = [
            item
            for item in _walk(page.dialogs[0])
            if isinstance(item, ft.ListTile)
        ]
        assert len(tiles) == 2
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_submit_without_project_reports_a_message(tmp_path):
    conn = open_database(tmp_path / "noproject.db")
    try:
        state = EditorState(conn)
        panel, _page, _view = _panel(state, FakeGateway())

        result = await panel.submit("Ciao")

        assert result is None
        assert "Apri o crea un progetto" in panel._error
    finally:
        conn.close()


def test_reload_provider_follows_the_settings_model(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "provider.db")
    try:
        settings = Settings()
        panel, _page, _view = _panel(
            state, FakeGateway(), settings=settings
        )
        panel._orchestrator = object()

        settings.model = STANDARD_MODEL
        panel.reload_provider()

        assert panel._orchestrator is None
        assert panel._privacy_note.visible is False
        assert panel._model_label.value == STANDARD_MODEL.rsplit("/", 1)[-1]
    finally:
        conn.close()


def test_refresh_context_reads_the_editor_chip(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "context.db")
    try:
        panel, _page, _view = _panel(state, FakeGateway())

        panel.refresh_context()

        assert panel._context_label.value == state.context_chip()
        assert panel._context_label.visible is True
        assert "blocco" in panel._context_label.value.lower()
    finally:
        conn.close()
