from __future__ import annotations

import flet as ft

from book_consultant.config import app_paths
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.ui import theme
from book_consultant.ui.editor import EditorView


class FakePage:
    def __init__(self) -> None:
        self.updates = 0
        self.dialogs: list[ft.Control] = []

    def run_task(self, handler) -> None:
        coroutine = handler()
        coroutine.close()

    def update(self, control: ft.Control | None = None) -> None:
        self.updates += 1

    def show_dialog(self, dialog: ft.Control) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        self.dialogs.clear()


def _walk(control: ft.Control):
    yield control
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        yield from _walk(content)
    for child in getattr(control, "controls", None) or []:
        yield from _walk(child)


def _fields(control: ft.Control) -> list[ft.TextField]:
    return [item for item in _walk(control) if isinstance(item, ft.TextField)]


def _buttons(control: ft.Control) -> list[str]:
    labels: list[str] = []
    for item in _walk(control):
        if isinstance(item, (ft.TextButton, ft.Button, ft.OutlinedButton)):
            value = getattr(item, "content", None)
            labels.append(value if isinstance(value, str) else "")
    return labels


def _view(tmp_path, state) -> tuple[EditorView, FakePage]:
    page = FakePage()
    view = EditorView(page, app_paths(tmp_path), state)
    return view, page


def test_build_without_project_shows_welcome(tmp_path):
    conn = open_database(tmp_path / "empty.db")
    try:
        view, _ = _view(tmp_path, EditorState(conn))
        control = view.build()
        assert "Crea il primo progetto" in _buttons(control)
        assert _fields(control) == []
    finally:
        conn.close()


def test_collapsed_sections_do_not_build_block_fields(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, _ = _view(tmp_path, state)
        assert len(_fields(view.build())) == 1

        section = state.tree()[0].section
        state.toggle_section(section.id)
        collapsed_view, _ = _view(tmp_path, state)
        assert _fields(collapsed_view.build()) == []

        state.toggle_section(section.id)
        expanded_view, _ = _view(tmp_path, state)
        assert len(_fields(expanded_view.build())) == 1
    finally:
        conn.close()


def test_add_block_rebuilds_only_expanded_body(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, _ = _view(tmp_path, state)
        control = view.build()
        section = state.tree()[0].section

        view._add_block(section.id)

        assert len(_fields(view.build())) == 2
        assert len(_fields(control)) >= 1
    finally:
        conn.close()


def test_typing_stages_text_and_marks_dirty(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, page = _view(tmp_path, state)
        view.build()
        block = state.blocks(state.tree()[0].section.id)[0]

        view._on_text(block.id, "ciao")

        assert state.versioning.has_pending(state.document.id)
        assert view.status.value == "Modifiche in sospeso"
        assert page.updates > 0
    finally:
        conn.close()


def test_toggle_block_updates_selection_and_border(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, _ = _view(tmp_path, state)
        view.build()
        block = state.blocks(state.tree()[0].section.id)[0]

        view._toggle_block(block.id)

        assert state.selection == {block.id}
        assert view.block_rows[block.id].border.top.color == theme.ACCENT
        assert view.selection_label.value == "1 blocco selezionato"

        view._toggle_block(block.id)
        assert state.selection == set()
        assert view.selection_label.value == ""
    finally:
        conn.close()
