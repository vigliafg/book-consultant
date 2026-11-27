"""Pannello chat: sessioni, streaming, personalità e card delle proposte."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

import flet as ft

from ..config import Settings
from ..editor import EditorState
from ..llm import (
    AGENT_LABELS,
    AGENT_PROFILES,
    DEFAULT_AGENT,
    LLMGateway,
    Orchestrator,
    Turn,
    apply_proposal,
    partial_reply,
    proposal_from_message,
    reject_proposal,
)
from ..llm.client import ProviderConfig
from ..llm.errors import GatewayError, MissingKeyError
from ..llm.proposals import ProposalError
from ..llm.tools import ToolError
from ..logs import log_event, redact
from ..models import Message, Session
from ..rendering.images import ImageGenerator, reference_data_url, store_image
from ..repo import Conflict, ValidationError
from ..research import DuckDuckGoProvider, ResearchRuntime, ResearchSearch, WebFetcher
from . import theme
from .editor import EditorView

CHAT_WIDTH = 380
STREAM_UPDATE_SECONDS = 0.08
MESSAGE_LIMIT = 200
NEW_SESSION_TITLE = "Nuova conversazione"

AGENT_STYLE = {
    "assistente": (ft.Icons.ASSISTANT, theme.ACCENT),
    "ricercatore": (ft.Icons.TRAVEL_EXPLORE, theme.GREEN),
    "integratore": (ft.Icons.ACCOUNT_TREE, theme.ACCENT),
    "rifinitore": (ft.Icons.TUNE, theme.PURPLE),
    "illustratore": (ft.Icons.PALETTE, theme.YELLOW),
    "editore": (ft.Icons.MENU_BOOK, theme.RED),
}

TOOL_LABELS = {
    "proposal.rewrite": "riscrittura",
    "proposal.insert": "inserimento",
    "proposal.delete": "eliminazione",
    "proposal.section": "sezione",
    "proposal.table": "tabella",
    "proposal.diagram": "diagramma",
    "proposal.image": "figura",
    "proposal.outline": "struttura",
    "research.note": "nota di ricerca",
    "web.search": "ricerca web",
    "web.fetch": "lettura pagina",
    "sources.search": "ricerca nelle fonti",
    "sources.read": "lettura fonte",
}


def make_orchestrator(state: EditorState, settings: Settings) -> Orchestrator:
    gateway = LLMGateway(ProviderConfig(model=settings.model))
    if not gateway.has_key:
        raise MissingKeyError(
            "Chiave OpenRouter assente: imposta OPENROUTER_API_KEY, "
            "~/openr.txt oppure il keyring."
        )
    research = None
    if state.is_open and state.project is not None:
        searcher = ResearchSearch([DuckDuckGoProvider()], max_results=5)
        fetcher = WebFetcher()
        research = ResearchRuntime(
            state.brain,
            state.project.id,
            searcher=searcher,
            fetcher=fetcher,
            enabled=settings.web_enabled,
        )
    return Orchestrator(state.brain, gateway, research=research)


class ChatPanel:
    """Chat con streaming, cambio personalità, sessioni e proposte."""

    def __init__(
        self,
        page: ft.Page,
        editor_view: EditorView,
        settings: Settings,
        *,
        on_close: Callable[[], None] | None = None,
        orchestrator_factory: Callable[[EditorState], Orchestrator] | None = None,
    ) -> None:
        self.page = page
        self.editor_view = editor_view
        self.settings = settings
        self.on_close = on_close
        self._orchestrator_factory = orchestrator_factory or (
            lambda state: make_orchestrator(state, self.settings)
        )
        self._orchestrator: Orchestrator | None = None
        self.agent = DEFAULT_AGENT
        self.session: Session | None = None
        self.messages: list[Message] = []
        self._project_id: str | None = None
        self._error = ""
        self._notice = ""
        self._running = False
        self._task: Any = None
        self._pending_user_text: str | None = None
        self._stream_buffer = ""
        self._stream_markdown: ft.Markdown | None = None
        self._stream_status: ft.Text | None = None
        self._streaming_control: ft.Control | None = None
        self._last_stream_update = 0.0
        self._mounted = False
        self._build_controls()
        self.panel = self._build_panel()
        self.refresh(update=False)

    @property
    def state(self) -> EditorState | None:
        return self.editor_view.state

    # --- costruzione ----------------------------------------------------

    def _build_controls(self) -> None:
        self._agent_dropdown = ft.Dropdown(
            label="Personalità",
            value=self.agent,
            options=[
                ft.dropdown.Option(
                    key=name, text=AGENT_PROFILES[name].label
                )
                for name in AGENT_PROFILES
            ],
            on_select=self._on_agent_selected,
            dense=True,
            text_size=12,
        )
        self._agent_hint = ft.Text(
            AGENT_PROFILES[self.agent].brief, size=10, color=theme.MUTED
        )
        self._model_label = ft.Text(
            self.settings.model.rsplit("/", 1)[-1],
            size=9,
            color=theme.BORDER,
            tooltip=self.settings.model,
        )
        self._privacy_note = ft.Text(
            "Tier Contributor: prompt e output possono essere usati da Meta.",
            size=9,
            color=theme.YELLOW,
            visible=self.settings.is_contributor_model,
        )
        self._session_dropdown = ft.Dropdown(
            label="Sessione",
            options=[],
            on_select=self._on_session_selected,
            dense=True,
            text_size=11,
            expand=True,
        )
        self._new_session_button = ft.IconButton(
            icon=ft.Icons.ADD_COMMENT,
            icon_size=18,
            tooltip="Nuova sessione",
            on_click=self._on_new_session,
        )
        self._history_button = ft.IconButton(
            icon=ft.Icons.HISTORY,
            icon_size=18,
            tooltip="Cronologia sessioni",
            on_click=self._on_history,
        )
        self._message_list = ft.ListView(
            expand=True,
            spacing=10,
            auto_scroll=True,
            padding=ft.Padding.only(left=12, right=12, top=10, bottom=8),
        )
        self._context_label = ft.Text("", size=10, color=theme.MUTED)
        self._activity = ft.Text("", size=10, color=theme.ACCENT)
        self._composer = ft.TextField(
            hint_text="Scrivi all'agente…",
            multiline=True,
            min_lines=1,
            max_lines=5,
            shift_enter=True,
            border=ft.NoInputBorder(),
            filled=True,
            fill_color=theme.PANEL_ALT,
            text_size=13,
            content_padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            on_submit=lambda _: self._start_send(),
        )
        self._send_button = ft.IconButton(
            icon=ft.Icons.SEND_ROUNDED,
            icon_color=theme.ACCENT,
            tooltip="Invia",
            on_click=lambda _: self._start_send(),
        )
        self._stop_button = ft.IconButton(
            icon=ft.Icons.STOP_ROUNDED,
            icon_color=theme.RED,
            tooltip="Ferma la risposta",
            on_click=lambda _: self.stop(),
            visible=False,
        )

    def _build_panel(self) -> ft.Control:
        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=10),
            content=ft.Row(
                controls=[
                    ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE, size=17,
                            color=theme.ACCENT),
                    ft.Text("Chat", size=14, weight=ft.FontWeight.W_600),
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=ft.Icons.CLOSE,
                        icon_size=16,
                        tooltip="Chiudi chat",
                        on_click=lambda _: self._close(),
                    ),
                ]
            ),
        )
        selector = ft.Container(
            padding=ft.Padding.only(left=12, right=12, bottom=8),
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(
                        controls=[
                            ft.Text("Personalità", size=11, color=theme.MUTED),
                            ft.Container(expand=True),
                            self._model_label,
                        ]
                    ),
                    self._agent_dropdown,
                    self._agent_hint,
                    self._privacy_note,
                    ft.Row(
                        spacing=2,
                        controls=[
                            self._session_dropdown,
                            self._new_session_button,
                            self._history_button,
                        ],
                    ),
                ],
            ),
        )
        composer = ft.Container(
            padding=ft.Padding.only(left=12, right=8, top=8, bottom=10),
            border=ft.Border.only(top=ft.BorderSide(1, theme.BORDER)),
            content=ft.Column(
                spacing=4,
                controls=[
                    ft.Row(
                        controls=[
                            self._context_label,
                            ft.Container(expand=True),
                            self._activity,
                        ]
                    ),
                    ft.Row(
                        spacing=4,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            self._composer,
                            self._send_button,
                            self._stop_button,
                        ],
                    ),
                ],
            ),
        )
        return ft.Container(
            width=CHAT_WIDTH,
            bgcolor=theme.PANEL,
            border=ft.Border.only(left=ft.BorderSide(1, theme.BORDER)),
            content=ft.Column(
                spacing=0,
                controls=[
                    header,
                    selector,
                    ft.Container(expand=True, content=self._message_list),
                    composer,
                ],
            ),
        )

    def build(self) -> ft.Control:
        return self.panel

    def mount(self) -> None:
        """Il pannello è nella pagina: da qui gli aggiornamenti sono validi."""
        self._mounted = True
        self.refresh(update=True)

    def _update(self, control: ft.Control | None = None) -> None:
        if self._mounted:
            self.page.update(control)

    # --- stato e sessioni ----------------------------------------------

    def refresh(self, *, update: bool = True) -> None:
        state = self.state
        open_ = state is not None and state.is_open
        self._project_id = state.project.id if open_ else None
        if not open_:
            self.session = None
            self.messages = []
        else:
            if self.session is None or self.session.project_id != state.project.id:
                self.session = None
                self.messages = []
                sessions = state.repos.sessions.list_for_project(
                    state.project.id, limit=30
                )
                if sessions:
                    self.session = sessions[0]
                    self.agent = self.session.last_agent or DEFAULT_AGENT
                    self._agent_dropdown.value = self.agent
                    self._agent_hint.value = AGENT_PROFILES[self.agent].brief
                    self.messages = state.repos.sessions.messages(
                        self.session.id, limit=MESSAGE_LIMIT
                    )
            elif self.session is not None:
                self.messages = state.repos.sessions.messages(
                    self.session.id, limit=MESSAGE_LIMIT
                )
        self._refresh_sessions()
        self._render_messages(update=update)
        self._update_state(update=update)

    def on_project_change(self) -> None:
        state = self.state
        project_id = (
            state.project.id
            if state is not None and state.is_open
            else None
        )
        if project_id != self._project_id:
            self.session = None
            self.messages = []
            self._error = ""
            self._notice = ""
        self.refresh()

    def reload_provider(self) -> None:
        """Il modello è cambiato: la prossima richiesta usa il nuovo provider."""
        self._orchestrator = None
        self._privacy_note.visible = self.settings.is_contributor_model
        self._model_label.value = self.settings.model.rsplit("/", 1)[-1]
        self._model_label.tooltip = self.settings.model
        self._update()

    def refresh_context(self, *, update: bool = True) -> None:
        state = self.state
        open_ = state is not None and state.is_open
        self._context_label.value = state.context_chip() if open_ else ""
        self._context_label.visible = bool(self._context_label.value)
        if update:
            self._update(self._context_label)

    def new_session(self) -> Session | None:
        state = self.state
        if state is None or not state.is_open:
            self._error = "Apri o crea un progetto per iniziare."
            self._render_messages()
            return None
        session = state.repos.sessions.create(
            state.project.id, NEW_SESSION_TITLE, agent=self.agent
        )
        self.session = session
        self.messages = []
        self._error = ""
        self._notice = ""
        self._refresh_sessions()
        self._session_dropdown.value = session.id
        self._render_messages()
        self._update_state()
        return session

    def load_session(self, session_id: str, *, update: bool = True) -> None:
        state = self.state
        if state is None:
            return
        session = state.repos.sessions.require(session_id)
        self.session = session
        self.agent = session.last_agent or DEFAULT_AGENT
        self._agent_dropdown.value = self.agent
        self._agent_hint.value = AGENT_PROFILES[self.agent].brief
        self.messages = state.repos.sessions.messages(
            session.id, limit=MESSAGE_LIMIT
        )
        self._error = ""
        self._notice = ""
        self._refresh_sessions()
        self._session_dropdown.value = session.id
        self._render_messages(update=update)
        self._update_state(update=update)

    def _ensure_session(self) -> Session:
        state = self.state
        if state is None or not state.is_open:
            raise ValidationError("Nessun progetto aperto")
        if self.session is None or self.session.project_id != state.project.id:
            self.session = state.repos.sessions.create(
                state.project.id, NEW_SESSION_TITLE, agent=self.agent
            )
            self._refresh_sessions()
        return self.session

    def _refresh_sessions(self) -> None:
        state = self.state
        sessions = (
            state.repos.sessions.list_for_project(state.project.id, limit=50)
            if state is not None and state.is_open
            else []
        )
        self._session_dropdown.options = [
            ft.dropdown.Option(key=item.id, text=_session_label(item))
            for item in sessions
        ]
        if self.session is not None and any(
            item.id == self.session.id for item in sessions
        ):
            self._session_dropdown.value = self.session.id
        elif not sessions:
            self._session_dropdown.value = None
        self._new_session_button.disabled = state is None or not state.is_open
        self._history_button.disabled = state is None or not state.is_open

    def _update_state(self, *, update: bool = True) -> None:
        state = self.state
        open_ = state is not None and state.is_open
        self._composer.disabled = not open_ or self._running
        self._send_button.disabled = not open_ or self._running
        self._session_dropdown.disabled = not open_ or self._running
        self._agent_dropdown.disabled = self._running
        self._new_session_button.disabled = not open_ or self._running
        self._history_button.disabled = not open_ or self._running
        self._context_label.value = state.context_chip() if open_ else ""
        self._context_label.visible = bool(self._context_label.value)
        if update:
            self._update()

    def _set_busy(self, busy: bool) -> None:
        self._running = busy
        self._send_button.visible = not busy
        self._stop_button.visible = busy
        self._composer.disabled = busy
        self._agent_dropdown.disabled = busy
        self._session_dropdown.disabled = busy
        self._new_session_button.disabled = busy
        self._history_button.disabled = busy
        if not busy:
            self._update_state(update=False)
        self._update()

    # --- invio e streaming ---------------------------------------------

    def _start_send(self) -> None:
        if self._running:
            return
        text = (self._composer.value or "").strip()
        if not text:
            return
        if self.state is None or not self.state.is_open:
            self._error = "Apri o crea un progetto per iniziare."
            self._render_messages()
            return
        self._task = self.page.run_task(self.submit, text)

    async def submit(self, text: str) -> Turn | None:
        text = text.strip()
        state = self.state
        if not text or self._running:
            return None
        if state is None or not state.is_open:
            self._error = "Apri o crea un progetto per iniziare."
            self._render_messages()
            return None
        try:
            orchestrator = self._orchestrator_instance()
            session = self._ensure_session()
        except Exception as exc:
            self._error = _friendly_error(exc)
            self._render_messages()
            return None

        self._running = True
        self._error = ""
        self._notice = ""
        self._pending_user_text = text
        self._stream_buffer = ""
        self._stream_markdown = ft.Markdown(
            "",
            selectable=True,
            extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
        )
        self._stream_status = ft.Text(
            "Risposta in arrivo…", size=10, color=theme.MUTED
        )
        self._streaming_control = self._streaming_bubble()
        self._activity.value = "Sto pensando…"
        self._composer.value = ""
        self._set_busy(True)
        self._render_messages(update=False)
        self._update()
        try:
            turn = await orchestrator.send(
                session.id,
                text,
                agent=self.agent,
                editor_context=state.context_payload(),
                on_text=self._on_stream_text,
                on_restart=self._on_stream_restart,
            )
            self.session = turn.session
            if self.session.title == NEW_SESSION_TITLE:
                with contextlib.suppress(Exception):
                    self.session = state.repos.sessions.update_title(
                        self.session.id, _compact(text, 60)
                    )
            if turn.permission_errors:
                self._notice = "Azioni non permesse bloccate: " + "; ".join(
                    turn.permission_errors
                )
            if not turn.protocol_ok:
                self._notice = (
                    "Il modello non ha rispettato il protocollo: la risposta "
                    "è mostrata come testo e nessuna azione è stata eseguita."
                )
            return turn
        except asyncio.CancelledError:
            self._notice = "Risposta interrotta."
            return None
        except Exception as exc:
            if isinstance(exc, MissingKeyError):
                self._orchestrator = None
            self._error = _friendly_error(exc)
            log_event(
                logging.WARNING,
                "invio non riuscito",
                error=type(exc).__name__,
                detail=redact(str(exc)),
            )
            return None
        finally:
            self._running = False
            self._pending_user_text = None
            self._streaming_control = None
            self._stream_markdown = None
            self._stream_status = None
            self._activity.value = ""
            self._set_busy(False)
            self._refresh_sessions()
            self._reload_messages(update=False)
            self._update()

    def stop(self) -> None:
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()

    def _orchestrator_instance(self) -> Orchestrator:
        if self._orchestrator is None:
            state = self.state
            if state is None:
                raise ValidationError("Nessun progetto aperto")
            self._orchestrator = self._orchestrator_factory(state)
        return self._orchestrator

    def _on_stream_text(self, chunk: str) -> None:
        self._stream_buffer += chunk
        reply = partial_reply(self._stream_buffer)
        if not reply or self._stream_markdown is None:
            return
        self._stream_markdown.value = reply
        if self._stream_status is not None:
            self._stream_status.value = "Sto scrivendo…"
        now = time.monotonic()
        if now - self._last_stream_update >= STREAM_UPDATE_SECONDS:
            self._last_stream_update = now
            self._update(self._stream_markdown)

    def _on_stream_restart(self) -> None:
        self._stream_buffer = ""
        if self._stream_markdown is not None:
            self._stream_markdown.value = ""
        if self._stream_status is not None:
            self._stream_status.value = "Ripristino della risposta…"
        self._update()

    def _streaming_bubble(self) -> ft.Control:
        return ft.Container(
            bgcolor=theme.PANEL_ALT,
            border_radius=12,
            padding=10,
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(
                        spacing=6,
                        controls=[
                            ft.ProgressRing(
                                width=12,
                                height=12,
                                stroke_width=2,
                                color=theme.ACCENT,
                            ),
                            self._stream_status,
                        ],
                    ),
                    self._stream_markdown,
                ],
            ),
        )

    # --- messaggi -------------------------------------------------------

    def _render_messages(self, *, update: bool = True) -> None:
        controls: list[ft.Control] = []
        if not self.messages and self._pending_user_text is None:
            controls.append(self._empty_state())
        for message in self.messages:
            controls.extend(self._message_controls(message))
        if self._pending_user_text is not None:
            controls.append(self._user_bubble(self._pending_user_text))
        if self._streaming_control is not None:
            controls.append(self._streaming_control)
        if self._error:
            controls.append(self._notice_bubble(self._error, theme.RED))
        if self._notice:
            controls.append(self._notice_bubble(self._notice, theme.YELLOW))
        self._message_list.controls = controls
        if update:
            self._update(self._message_list)

    def _message_controls(self, message: Message) -> list[ft.Control]:
        if message.role == "user":
            return [self._user_bubble(message.content)]
        if message.role == "assistant":
            return [self._assistant_bubble(message)]
        return [
            ft.Text(message.content, size=10, color=theme.BORDER, italic=True)
        ]

    def _user_bubble(self, text: str) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.END,
            controls=[
                ft.Container(
                    width=CHAT_WIDTH - 80,
                    bgcolor=ft.Colors.with_opacity(0.22, theme.ACCENT),
                    border_radius=12,
                    padding=10,
                    content=ft.Text(text, size=13, selectable=True),
                )
            ],
        )

    def _assistant_bubble(self, message: Message) -> ft.Control:
        agent = message.agent or DEFAULT_AGENT
        icon, color = AGENT_STYLE.get(agent, (ft.Icons.ASSISTANT, theme.ACCENT))
        label = AGENT_LABELS.get(agent, agent)
        controls: list[ft.Control] = [
            ft.Row(
                spacing=6,
                controls=[
                    ft.Icon(icon, size=14, color=color),
                    ft.Text(label, size=11, weight=ft.FontWeight.W_600),
                    ft.Container(expand=True),
                    ft.Text(_clock(message.created_at), size=9,
                            color=theme.BORDER),
                ],
            ),
            ft.Markdown(
                message.content,
                selectable=True,
                extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
            ),
        ]
        proposal = proposal_from_message(message)
        if proposal is not None:
            controls.append(self._proposal_card(message, proposal))
        tool_calls = message.meta.get("tool_calls") or []
        if tool_calls:
            labels = ", ".join(
                dict.fromkeys(
                    TOOL_LABELS.get(
                        str(call.get("tool") or ""),
                        str(call.get("tool") or ""),
                    )
                    for call in tool_calls
                    if isinstance(call, dict)
                )
            )
            controls.append(
                ft.Text(
                    f"Strumenti usati: {labels}",
                    size=9,
                    color=theme.MUTED,
                )
            )
        errors = message.meta.get("permission_errors") or []
        if errors:
            controls.append(
                ft.Text(
                    "Azioni bloccate: " + "; ".join(str(item) for item in errors),
                    size=10,
                    color=theme.YELLOW,
                )
            )
        if message.meta and message.meta.get("protocol_ok") is False:
            controls.append(
                ft.Text(
                    "Risposta non strutturata: nessuna azione eseguita.",
                    size=10,
                    color=theme.YELLOW,
                )
            )
        return ft.Container(
            bgcolor=theme.PANEL_ALT,
            border_radius=12,
            padding=10,
            content=ft.Column(spacing=6, controls=controls),
        )

    def _proposal_card(self, message: Message, proposal) -> ft.Control:
        status = proposal.status
        color = {
            "pending": theme.YELLOW,
            "applied": theme.GREEN,
            "rejected": theme.MUTED,
        }.get(status, theme.MUTED)
        tools = ", ".join(
            dict.fromkeys(
                TOOL_LABELS.get(action.tool, action.tool)
                for action in proposal.actions
            )
        )
        count = len(proposal.actions)
        summary = f"{count} modifica" if count == 1 else f"{count} modifiche"
        controls: list[ft.Control] = [
            ft.Row(
                controls=[
                    ft.Icon(ft.Icons.EDIT_NOTE, size=14, color=color),
                    ft.Text("Proposta", size=11, weight=ft.FontWeight.W_600),
                    ft.Container(expand=True),
                    _chip(status, color),
                ]
            ),
            ft.Text(
                self._target_label(proposal),
                size=10,
                color=theme.MUTED,
            ),
            ft.Text(
                f"{summary} · {tools}",
                size=10,
                color=theme.MUTED,
            ),
        ]
        if proposal.stale:
            controls.append(
                ft.Text(
                    "Obsoleta: il documento è cambiato. Rifiuta e chiedi una "
                    "nuova proposta.",
                    size=10,
                    color=theme.YELLOW,
                )
            )
        buttons: list[ft.Control] = [
            ft.TextButton(
                "Modifica",
                on_click=lambda _, mid=message.id: self._edit_proposal(mid),
            ),
            ft.TextButton(
                "Dettagli",
                on_click=lambda _, mid=message.id: self._show_details(mid),
            ),
        ]
        if status == "pending":
            buttons.append(
                ft.TextButton(
                    "Rifiuta",
                    on_click=lambda _, mid=message.id: self._reject(mid),
                )
            )
            buttons.append(
                ft.TextButton(
                    "Applica",
                    on_click=lambda _, mid=message.id: self._apply(mid),
                    disabled=proposal.stale,
                )
            )
        controls.append(ft.Row(spacing=4, controls=buttons))
        return ft.Container(
            bgcolor=theme.PANEL,
            border=ft.Border.all(1, theme.BORDER),
            border_radius=10,
            padding=8,
            content=ft.Column(spacing=4, controls=controls),
        )

    def _target_label(self, proposal) -> str:
        target = proposal.target or {}
        kind = target.get("kind")
        identifier = str(target.get("id") or "")
        state = self.state
        if kind == "outline":
            return "Struttura del documento"
        if kind == "research_note":
            return "Sorgenti · nuova nota di ricerca"
        if kind == "section":
            section = (
                state.repos.sections.get(identifier) if state is not None else None
            )
            title = section.title if section is not None else identifier[-8:]
            return f"Sezione · {title}"
        if kind == "block":
            block = (
                state.repos.blocks.get(identifier) if state is not None else None
            )
            if block is not None:
                return f"Blocco · {_compact(block.text, 48) or block.type}"
            return f"Blocco · {identifier[-8:]}"
        return "Documento"

    def _empty_state(self) -> ft.Control:
        open_ = self.state is not None and self.state.is_open
        if not open_:
            title = "Apri o crea un progetto"
            detail = "La chat lavora sul documento aperto nell'editor."
        else:
            title = "Chiedi una mano all'agente"
            detail = "Il contesto dell'editor viaggia con ogni messaggio."
        return ft.Container(
            padding=ft.Padding.only(left=10, right=10, top=24, bottom=10),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Icon(
                        ft.Icons.CHAT_BUBBLE_OUTLINE,
                        size=34,
                        color=theme.BORDER,
                    ),
                    ft.Text(
                        title,
                        size=14,
                        weight=ft.FontWeight.W_600,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        detail,
                        size=11,
                        color=theme.MUTED,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
            ),
        )

    def _notice_bubble(self, text: str, color: str) -> ft.Control:
        return ft.Container(
            bgcolor=ft.Colors.with_opacity(0.12, color),
            border_radius=8,
            padding=8,
            content=ft.Text(text, size=10, color=color, selectable=True),
        )

    def _reload_messages(self, *, update: bool = True) -> None:
        state = self.state
        if state is None or self.session is None:
            self.messages = []
        else:
            self.messages = state.repos.sessions.messages(
                self.session.id, limit=MESSAGE_LIMIT
            )
        self._render_messages(update=update)

    # --- proposte -------------------------------------------------------

    def _apply(self, message_id: str) -> None:
        state = self.state
        if state is None:
            return
        result = None
        try:
            result = apply_proposal(state, message_id)
        except Exception as exc:
            self._error = _friendly_error(exc)
        else:
            self._error = ""
            self._notice = ""
        self._refresh_sessions()
        self._reload_messages(update=False)
        self.editor_view.refresh()
        self._update()
        if result is not None:
            pending = self._pending_images(result.changed_block_ids)
            if pending and self.settings.image_generation:
                self._notice = "Generazione delle figure in corso…"
                self._update()
                self.page.run_task(self._generate_images, pending)

    def _pending_images(self, block_ids: tuple[str, ...]) -> list[str]:
        state = self.state
        if state is None:
            return []
        pending: list[str] = []
        for block_id in block_ids:
            block = state.repos.blocks.get(block_id)
            if (
                block is not None
                and block.type == "image"
                and str(block.attrs.get("status") or "") == "requested"
            ):
                pending.append(block_id)
        return pending

    async def _generate_images(self, block_ids: list[str]) -> None:
        state = self.state
        if state is None:
            return
        generator = ImageGenerator(model=self.settings.image_model)
        if not generator.has_key:
            self._notice = (
                "Figura non generata: chiave OpenRouter assente."
            )
            self._update()
            return
        errors: list[str] = []
        done = 0
        for block_id in block_ids:
            block = state.repos.blocks.get(block_id)
            if block is None or block.type != "image":
                continue
            attrs = block.attrs
            if str(attrs.get("status") or "") != "requested":
                continue
            references: list[str] = []
            for asset_id in attrs.get("references") or []:
                try:
                    references.append(
                        reference_data_url(
                            state, self.editor_view.paths, str(asset_id)
                        )
                    )
                except Exception as exc:  # asset mancante: si prosegue
                    errors.append(_friendly_error(exc))
            try:
                image = await generator.agenerate(
                    str(attrs.get("prompt") or block.text),
                    aspect_ratio=str(attrs.get("aspect_ratio") or "1:1"),
                    references=references,
                )
                store_image(state, block, image, self.editor_view.paths)
                done += 1
            except Exception as exc:
                errors.append(_friendly_error(exc))
        if done:
            self._notice = (
                f"{done} figura generata." if done == 1 else f"{done} figure generate."
            )
        if errors:
            self._notice = "; ".join(dict.fromkeys(errors))
        self.editor_view.refresh()
        self._reload_messages(update=False)
        self._update()

    def _reject(self, message_id: str) -> None:
        state = self.state
        if state is None:
            return
        try:
            reject_proposal(state, message_id)
        except Exception as exc:
            self._error = _friendly_error(exc)
        else:
            self._error = ""
            self._notice = ""
        self._refresh_after_change()

    def _refresh_after_change(self) -> None:
        self._reload_messages(update=False)
        self._update_state(update=False)
        self._update()

    def _edit_proposal(self, message_id: str) -> None:
        state = self.state
        if state is None:
            return
        message = state.repos.sessions.require_message(message_id)
        proposal = proposal_from_message(message)
        if proposal is None:
            return
        tools = ", ".join(
            TOOL_LABELS.get(action.tool, action.tool)
            for action in proposal.actions
        )
        self._composer.value = (
            f"Modifica la proposta ({tools}) in questo modo: "
        )
        self.page.run_task(self._composer.focus)
        self._update(self._composer)

    def _show_details(self, message_id: str) -> None:
        state = self.state
        if state is None:
            return
        message = state.repos.sessions.require_message(message_id)
        proposal = proposal_from_message(message)
        if proposal is None:
            return
        action_controls: list[ft.Control] = []
        for action in proposal.actions:
            action_controls.append(
                ft.Container(
                    bgcolor=theme.PANEL,
                    border_radius=8,
                    padding=8,
                    content=ft.Column(
                        spacing=4,
                        tight=True,
                        controls=[
                            ft.Text(
                                action.tool,
                                size=11,
                                weight=ft.FontWeight.W_600,
                                color=theme.ACCENT,
                            ),
                            ft.Text(
                                json.dumps(
                                    action.args,
                                    ensure_ascii=False,
                                    indent=2,
                                ),
                                size=10,
                                selectable=True,
                                font_family="monospace",
                            ),
                        ],
                    ),
                )
            )
        content = ft.Column(
            spacing=8,
            tight=True,
            scroll=ft.ScrollMode.AUTO,
            width=620,
            controls=[
                ft.Text(
                    f"Target: {self._target_label(proposal)}",
                    size=12,
                ),
                ft.Text(
                    f"Revisione base: {proposal.base_revision_id or '—'}",
                    size=11,
                    color=theme.MUTED,
                ),
                *action_controls,
                ft.Text("Risposta dell'agente", size=11,
                        weight=ft.FontWeight.W_600),
                ft.Markdown(
                    message.content,
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                ),
            ],
        )
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Dettagli proposta"),
                content=content,
                actions=[
                    ft.TextButton(
                        "Chiudi",
                        on_click=lambda _: self.page.pop_dialog(),
                    )
                ],
            )
        )

    # --- dialoghi sessioni ---------------------------------------------

    def _on_history(self, _event: ft.Event[ft.Control] | None = None) -> None:
        state = self.state
        if state is None or not state.is_open:
            return
        sessions = state.repos.sessions.list_for_project(
            state.project.id, limit=50
        )
        if not sessions:
            self._notice = "Nessuna sessione salvata per questo progetto."
            self._render_messages()
            return
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Sessioni"),
                content=ft.Column(
                    spacing=2,
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    width=560,
                    controls=[
                        ft.ListTile(
                            leading=ft.Icon(
                                AGENT_STYLE.get(
                                    item.last_agent or DEFAULT_AGENT,
                                    (ft.Icons.ASSISTANT, theme.ACCENT),
                                )[0],
                                size=17,
                                color=theme.ACCENT,
                            ),
                            title=ft.Text(item.title, size=12),
                            subtitle=ft.Text(
                                _session_label(item), size=10,
                                color=theme.MUTED
                            ),
                            on_click=lambda _, sid=item.id: (
                                self._pick_session(sid)
                            ),
                        )
                        for item in sessions
                    ],
                ),
                actions=[
                    ft.TextButton(
                        "Chiudi",
                        on_click=lambda _: self.page.pop_dialog(),
                    )
                ],
            )
        )

    def _pick_session(self, session_id: str) -> None:
        self.page.pop_dialog()
        self.load_session(session_id)

    # --- eventi ---------------------------------------------------------

    def _on_agent_selected(self, event: ft.Event[ft.Dropdown]) -> None:
        self.agent = event.control.value or DEFAULT_AGENT
        self._agent_hint.value = AGENT_PROFILES[self.agent].brief
        self._update()

    def _on_session_selected(self, event: ft.Event[ft.Dropdown]) -> None:
        session_id = event.control.value
        if session_id:
            self.load_session(session_id)

    def _on_new_session(
        self, _event: ft.Event[ft.Control] | None = None
    ) -> None:
        self.new_session()

    def _close(self) -> None:
        if self.on_close is not None:
            self.on_close()

    def dispose(self) -> None:
        self.stop()


def _chip(text: str, color: str) -> ft.Control:
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
        bgcolor=ft.Colors.with_opacity(0.16, color),
        border_radius=6,
        content=ft.Text(text, size=9, color=color),
    )


def _session_label(session: Session) -> str:
    agent = AGENT_LABELS.get(
        session.last_agent or DEFAULT_AGENT,
        session.last_agent or "—",
    )
    stamp = _clock(session.started_at)
    title = session.title or NEW_SESSION_TITLE
    return f"{title} · {agent} · {stamp}"


def _clock(value: str) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return ""
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime("%H:%M")


def _compact(text: str, limit: int) -> str:
    flattened = " ".join(text.split())
    return flattened[:limit] + ("…" if len(flattened) > limit else "")


def _friendly_error(exc: Exception) -> str:
    if isinstance(
        exc,
        (GatewayError, Conflict, ToolError, ProposalError, ValidationError),
    ):
        message = str(exc).strip()
        return message or "Operazione non riuscita."
    return f"Errore imprevisto ({type(exc).__name__}). Riprova."


__all__ = ["ChatPanel", "make_orchestrator"]
