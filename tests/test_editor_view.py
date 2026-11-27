from __future__ import annotations

from pathlib import Path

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
    title = getattr(control, "title", None)
    if isinstance(title, ft.Control):
        yield from _walk(title)
    for child in getattr(control, "controls", None) or []:
        yield from _walk(child)
    for child in getattr(control, "actions", None) or []:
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
        assert view.selection_label.value == "blocco 1"

        view._toggle_block(block.id)
        assert state.selection == set()
        assert view.selection_label.value == ""
    finally:
        conn.close()


def _texts(control: ft.Control) -> list[str]:
    return [
        item.value
        for item in _walk(control)
        if isinstance(item, ft.Text) and item.value
    ]


def test_index_lists_all_sections_and_opens(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        state.rename_section(root.id, "Introduzione")
        child = state.add_section("Approfondimento", root.id)
        state.rename_section(child.id, "Approfondimento")
        view, _ = _view(tmp_path, state)
        view.build()

        assert view.index_panel.visible is False
        view.toggle_index()

        assert view.index_panel.visible is True
        assert view.index_icon.icon == ft.Icons.CLOSE
        assert view.index_panel.content is not None
        texts = _texts(view.index_panel.content)
        assert "Indice" in texts
        assert "Introduzione" in texts
        assert "Approfondimento" in texts

        view.toggle_index()
        assert view.index_panel.visible is False
    finally:
        conn.close()


def test_index_shows_bookmarks_section(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        view, _ = _view(tmp_path, state)
        view.build()
        view.toggle_index()

        assert "Nessun segnalibro: usa la stella su una sezione." in _texts(
            view.index_panel.content
        )

        view._toggle_bookmark(root.id)

        assert state.tree()[0].section.bookmarked is True
        texts = _texts(view.index_panel.content)
        assert "Segnalibri" in texts
        assert texts.count(state.tree()[0].section.title) >= 2
    finally:
        conn.close()


def test_collapse_and_expand_all_from_toolbar(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        state.add_section("Seconda")
        view, _ = _view(tmp_path, state)
        view.build()

        view.collapse_all()
        assert all(item.section.collapsed for item in state.outline())
        assert _fields(view.body) == []

        view.expand_all()
        assert not any(item.section.collapsed for item in state.outline())
        # Solo la sezione radice ha un blocco: l'altra è espansa ma vuota.
        assert len(_fields(view.body)) == 1
        assert root.collapsed is False
    finally:
        conn.close()


def test_focus_mode_hides_chrome_and_labels_section(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        state.rename_section(root.id, "Capitolo unico")
        other = state.add_section("Da nascondere")
        view, _ = _view(tmp_path, state)
        view.build()

        view.enter_focus(root.id)

        assert view.focus_mode is True
        assert view.focus_banner.visible is True
        assert view.actions.visible is False
        assert view.title_block.visible is False
        assert "Capitolo unico" in view.focus_label.value
        by_id = {entry.section.id: entry.section for entry in state.outline()}
        assert by_id[root.id].collapsed is False
        assert by_id[other.id].collapsed is True

        view.exit_focus()
        assert view.focus_mode is False
        assert view.focus_banner.visible is False
        assert view.actions.visible is True
        assert view.title_block.visible is True
    finally:
        conn.close()


def test_jump_to_collapses_other_sections(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        first = state.tree()[0].section
        second = state.add_section("Seconda")
        view, _ = _view(tmp_path, state)
        view.build()

        view.jump_to(second.id)

        assert view.focused_section_id == second.id
        by_id = {entry.section.id: entry.section for entry in state.outline()}
        assert by_id[second.id].collapsed is False
        assert by_id[first.id].collapsed is True
    finally:
        conn.close()


def test_ctrl_s_saves_and_escape_exits_focus(tmp_path):
    from types import SimpleNamespace

    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, _ = _view(tmp_path, state)
        view.build()
        before = state.repos.revisions.count(state.document.id)
        block = state.blocks(state.tree()[0].section.id)[0]
        view._on_text(block.id, "Salvataggio da tastiera")

        assert view.handle_key(SimpleNamespace(key="s", ctrl=True)) is True
        assert state.repos.revisions.count(state.document.id) == before + 1
        assert view.status.value.startswith("Salvato")

        view.enter_focus(state.tree()[0].section.id)
        assert view.handle_key(SimpleNamespace(key="Escape", ctrl=False)) is True
        assert view.focus_mode is False
        assert view.handle_key(SimpleNamespace(key="x", ctrl=False)) is False
    finally:
        conn.close()


def test_pending_text_shows_unsaved_status(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, _ = _view(tmp_path, state)
        view.build()
        state.set_block_text(
            state.blocks(state.tree()[0].section.id)[0].id, "in sospeso"
        )

        view._sync_status()

        assert view.status.value == "Modifiche in sospeso"
        assert view.status.color == theme.YELLOW
    finally:
        conn.close()


def test_chip_shows_block_caret_and_hides_on_clear(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        block = state.blocks(state.tree()[0].section.id)[0]
        view, _ = _view(tmp_path, state)
        view.build()

        assert view.chip_bar.visible is False

        view._focus_block(block.id)

        assert view.chip_bar.visible is True
        assert view.selection_label.value == "blocco 1 · cursore 0"

        view.clear_context()

        assert view.chip_bar.visible is False
        assert view.selection_label.value == ""
        assert state.selection == set()
    finally:
        conn.close()


def test_chip_reports_text_selection(tmp_path):
    import flet as ft

    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        block = state.blocks(state.tree()[0].section.id)[0]
        state.set_block_text(block.id, "Testo da selezionare")
        state.flush()
        view, _ = _view(tmp_path, state)
        view.build()

        view._on_selection_change(
            block.id,
            type("Evento", (), {"selection": ft.TextSelection(2, 7)})(),
        )

        assert view.selection_label.value == "blocco 1 · selezione 2–7"
        assert view.chip_bar.visible is True
    finally:
        conn.close()


def test_typing_updates_caret_without_rebuilding_chip(tmp_path):
    import flet as ft

    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        block = state.blocks(state.tree()[0].section.id)[0]
        view, _ = _view(tmp_path, state)
        view.build()

        view._on_text(block.id, "ciao", ft.TextSelection(4, 4))

        assert state.context.active_block_id == block.id
        assert state.context.caret == 4
    finally:
        conn.close()


def test_section_click_selects_with_ctrl_and_shift(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        state.rename_section(root.id, "Prima")
        second = state.add_section("Seconda")
        third = state.add_section("Terza")
        view, _ = _view(tmp_path, state)
        view.build()

        view._section_click(root.id)
        assert state.context.sections == (root.id,)
        assert view.selection_label.value == "sezione 1 · Prima"
        assert view.chip_bar.visible is True

        view._ctrl_down = True
        view._section_click(second.id)
        assert state.context.sections == (root.id, second.id)
        assert view.selection_label.value == "2 sezioni selezionate"

        view._shift_down = True
        view._section_click(third.id)
        # L'ancora è l'ultima sezione cliccata: l'intervallo parte da lì.
        assert state.context.sections == (second.id, third.id)
        assert view.selection_label.value == "2 sezioni selezionate"
    finally:
        conn.close()


def test_section_title_click_does_not_collapse(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        root = state.tree()[0].section
        view, _ = _view(tmp_path, state)
        view.build()

        view._section_click(root.id)

        assert state.repos.sections.require(root.id).collapsed is False
        view._toggle_section(root.id)
        assert state.repos.sections.require(root.id).collapsed is True
    finally:
        conn.close()


def test_index_click_selects_and_jumps(tmp_path):
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        first = state.tree()[0].section
        second = state.add_section("Seconda")
        view, _ = _view(tmp_path, state)
        view.build()
        view.toggle_index()

        view._index_click(second.id)

        assert state.context.sections == (second.id,)
        assert view.focused_section_id == second.id
        by_id = {entry.section.id: entry.section for entry in state.outline()}
        assert by_id[second.id].collapsed is False
        assert by_id[first.id].collapsed is True
        assert view.selection_label.value == "sezione 2 · Seconda"
    finally:
        conn.close()


def test_import_preview_and_append(tmp_path):
    from book_consultant.importer import read_document

    fixture = (
        Path(__file__).parent / "fixtures" / "import" / "sample.md"
    )
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        document_id = state.document.id
        before = state.repos.sections.count_for_document(document_id)
        view, page = _view(tmp_path, state)
        view.build()
        result = read_document(fixture)

        view._show_import_preview(result)

        assert page.dialogs
        texts = _texts(page.dialogs[-1])
        assert any("Importa «sample.md»" in text for text in texts)
        assert any("Struttura" in text for text in texts)
        assert any("4 sezioni" in text for text in texts)

        view._apply_import(result, "append")

        assert page.dialogs == []
        assert state.repos.sections.count_for_document(document_id) == (
            before + result.section_count
        )
        assert view.status.value.startswith("Importate")
        hits = state.brain.search(state.project.id, "struttura")
        assert hits
    finally:
        conn.close()


def test_import_as_new_project(tmp_path):
    from book_consultant.importer import read_document

    fixture = (
        Path(__file__).parent / "fixtures" / "import" / "sample.md"
    )
    conn = open_database(tmp_path / "editor.db")
    try:
        state = EditorState.create(conn, "Libro")
        view, page = _view(tmp_path, state)
        view.build()

        view._apply_import(read_document(fixture), "new")

        assert state.project.name == "Il mestiere di scrivere"
        assert state.repos.sections.count_for_document(state.document.id) == 4
        assert view.project_label.value == "Il mestiere di scrivere"
        assert page.dialogs == []
    finally:
        conn.close()


def test_context_change_callback_fires_on_build(tmp_path):
    conn = open_database(tmp_path / "context.db")
    try:
        state = EditorState.create(conn, "Libro")
        page = FakePage()
        calls: list[bool] = []
        view = EditorView(
            page,
            app_paths(tmp_path),
            state,
            on_context_change=lambda: calls.append(True),
        )

        view.build()

        assert calls
    finally:
        conn.close()
