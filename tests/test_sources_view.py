from __future__ import annotations

import flet as ft

from book_consultant.config import Settings, app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.ui.shell import Shell


class FakePage:
    def __init__(self) -> None:
        self.theme_mode = ft.ThemeMode.DARK
        self.updates = 0
        self.dialogs: list[ft.Control] = []

    def update(self, control: ft.Control | None = None) -> None:
        self.updates += 1

    def show_dialog(self, dialog: ft.Control) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        self.dialogs.clear()

    def run_task(self, handler, *args, **kwargs):
        coroutine = handler(*args, **kwargs)
        coroutine.close()
        return None


def _shell(tmp_path):
    paths = app_paths(tmp_path)
    paths.ensure()
    conn = open_database(paths.database)
    state = EditorState.create(conn, "Libro")
    page = FakePage()
    shell = Shell(page, paths, Settings(), "Database pronto", conn)
    shell.build()
    shell.on_mounted()
    return shell, page, state


def _open_sources(shell) -> None:
    shell.view = "sources"
    shell._render_main()


def test_sources_view_lists_notes_and_web_pages(tmp_path):
    shell, _page, state = _shell(tmp_path)
    try:
        assert state.project is not None
        note = state.repos.sources.create(
            state.project.id,
            "research",
            "Nota di ricerca",
            mime="text/markdown",
            extracted_text="# Nota di ricerca\n\nSintesi verificata.",
            metadata={
                "abstract": "Sintesi verificata.",
                "query": "tema",
                "model": "fake/model",
                "citations": [{"title": "Pagina", "url": "https://example.com/"}],
            },
        )
        web = state.repos.sources.create(
            state.project.id,
            "web",
            "Pagina web",
            mime="text/html",
            extracted_text="Contenuto archiviato.",
            sha256="d" * 64,
            metadata={
                "url": "https://example.com/pagina",
                "accessed_at": "2026-11-27T10:00:00Z",
            },
        )

        _open_sources(shell)
        panel = shell.sources_panel

        assert shell.main_area.content is panel.panel
        assert "1 note · 1 web" in panel.status.value
        assert len(panel.list.controls) == 2

        panel._select(note.id)
        markdown = [
            control.content
            for control in panel.detail.controls
            if isinstance(control, ft.Container)
            and isinstance(control.content, ft.Markdown)
        ]
        assert markdown and "Sintesi verificata." in markdown[0].value

        panel._select(web.id)
        texts = [
            control.value
            for control in panel.detail.controls
            if isinstance(control, ft.Text)
        ]
        joined = "\n".join(texts)
        assert "https://example.com/pagina" in joined
        assert "Contenuto archiviato." in joined
    finally:
        shell.conn.close()


def test_sources_view_has_an_empty_state(tmp_path):
    shell, _page, _state = _shell(tmp_path)
    try:
        _open_sources(shell)
        panel = shell.sources_panel

        assert panel.status.value == ""
        assert panel.sources == []
        card = panel.list.controls[0]
        assert isinstance(card, ft.Container)
        assert "Nessuna fonte" in card.content.value
    finally:
        shell.conn.close()
