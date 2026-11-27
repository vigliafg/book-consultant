from __future__ import annotations

import flet as ft

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.exporters import Preflight
from book_consultant.ui.export import ExportDialog
from book_consultant.ui.preview import PreviewPanel


class FakePage:
    def __init__(self) -> None:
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


class FakeEditorView:
    def __init__(self, state: EditorState) -> None:
        self.state = state
        self.refreshes = 0

    def refresh(self, **kwargs) -> None:
        self.refreshes += 1


def _fixture(tmp_path, name="export-view.db"):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / name)
    state = EditorState.create(conn, "Libro di prova", author="Ada")
    block = state.repos.blocks.list_for_section(
        state.tree()[0].section.id
    )[0]
    state.repos.blocks.update_text(block.id, "Testo nella anteprima.")
    return conn, state, paths, block


def test_export_dialog_shows_only_available_formats(tmp_path):
    conn, state, paths, _block = _fixture(tmp_path)
    try:
        page = FakePage()
        view = FakeEditorView(state)
        preflight = Preflight(
            pandoc=None,
            pdf_engine=None,
            messages=("Pandoc non trovato.", "Nessun motore LaTeX."),
        )

        dialog = ExportDialog(page, view, paths, preflight=preflight)

        assert dialog.format == "md"
        assert [option.key for option in dialog._format.options] == ["md"]
        assert any(
            "Pandoc non trovato" in (item.value or "")
            for item in dialog._messages.controls
        )
    finally:
        conn.close()


def test_export_dialog_writes_markdown_and_refreshes(tmp_path):
    conn, state, paths, _block = _fixture(tmp_path)
    try:
        page = FakePage()
        view = FakeEditorView(state)
        preflight = Preflight(
            pandoc="/usr/bin/pandoc", pdf_engine="/usr/bin/lualatex"
        )
        dialog = ExportDialog(page, view, paths, preflight=preflight)
        destination = paths.exports / "libro.md"
        dialog.format = "md"
        dialog._format.value = "md"
        dialog._destination.value = str(destination)

        dialog.export()

        assert destination.exists()
        assert "Testo nella anteprima." in destination.read_text(
            encoding="utf-8"
        )
        assert "Esportato in" in dialog._status.value
        assert view.refreshes == 1
        assert page.updates > 0
    finally:
        conn.close()


def test_export_dialog_requires_an_open_project(tmp_path):
    paths = app_paths(tmp_path / "home")
    paths.ensure()
    conn = open_database(tmp_path / "empty.db")
    try:
        state = EditorState(conn)
        page = FakePage()
        view = FakeEditorView(state)
        dialog = ExportDialog(
            page,
            view,
            paths,
            preflight=Preflight(
                pandoc="/usr/bin/pandoc", pdf_engine="/usr/bin/lualatex"
            ),
        )

        dialog.export()

        assert "Apri o crea un progetto" in dialog._status.value
        assert page.updates > 0
    finally:
        conn.close()


def test_preview_panel_renders_markdown_and_opens_fullscreen(tmp_path):
    conn, state, paths, block = _fixture(tmp_path, "preview.db")
    try:
        page = FakePage()
        view = FakeEditorView(state)
        panel = PreviewPanel(page, view, paths)

        panel.build()

        assert "# Capitolo 1" in panel.markdown.value
        assert "Testo nella anteprima." in panel.markdown.value
        assert "1 sezioni" in panel.status.value

        state.repos.blocks.update_text(block.id, "Testo aggiornato.")
        panel.refresh()
        assert "Testo aggiornato." in panel.markdown.value

        panel.show_fullscreen()
        assert page.dialogs
    finally:
        conn.close()


def test_preview_without_project_shows_a_hint(tmp_path):
    conn = open_database(tmp_path / "preview-empty.db")
    try:
        state = EditorState(conn)
        page = FakePage()
        view = FakeEditorView(state)
        panel = PreviewPanel(page, view, app_paths(tmp_path / "home"))

        panel.build()

        assert "Apri o crea un progetto" in panel.markdown.value
        assert panel.status.value == ""
    finally:
        conn.close()
