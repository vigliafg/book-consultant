from __future__ import annotations

from types import SimpleNamespace

import flet as ft

from book_consultant.config import STANDARD_MODEL, Settings, app_paths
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
    EditorState.create(conn, "Libro")
    page = FakePage()
    settings = Settings()
    shell = Shell(page, paths, settings, "Database pronto", conn)
    shell.build()
    shell.on_mounted()
    return shell, page, settings


def test_shell_builds_chat_on_the_open_project(tmp_path):
    shell, _page, _settings = _shell(tmp_path)
    try:
        assert shell.chat_panel.state is not None
        assert shell.chat_panel.state.project.name == "Libro"
        assert shell.chat_panel._composer.disabled is False
        assert shell.project_chip.value == "Libro"
    finally:
        shell.conn.close()


def test_apply_model_updates_settings_status_and_chat(tmp_path):
    shell, page, settings = _shell(tmp_path)
    try:
        shell._apply_model(STANDARD_MODEL)

        assert settings.model == STANDARD_MODEL
        assert shell.model_label.value == STANDARD_MODEL
        assert shell.privacy_chip.content.value == "Standard"
        assert shell.chat_panel.settings.model == STANDARD_MODEL
        assert shell.chat_panel._orchestrator is None
        assert shell.chat_panel._privacy_note.visible is False
        assert page.updates > 0
    finally:
        shell.conn.close()


def test_toggle_chat_hides_and_shows_the_panel(tmp_path):
    shell, page, _settings = _shell(tmp_path)
    try:
        assert shell.chat_panel.panel.visible is True

        shell._toggle_chat(None)
        assert shell.chat_panel.panel.visible is False

        shell._toggle_chat(None)
        assert shell.chat_panel.panel.visible is True
        assert page.updates > 0
    finally:
        shell.conn.close()


def test_preview_view_uses_the_preview_panel(tmp_path):
    shell, _page, _settings = _shell(tmp_path)
    try:
        shell.view = "preview"
        shell._render_main()

        assert shell.main_area.content is shell.preview_panel.panel
        assert "# Capitolo 1" in shell.preview_panel.markdown.value
    finally:
        shell.conn.close()


def test_export_action_opens_the_dialog(tmp_path):
    shell, page, _settings = _shell(tmp_path)
    try:
        shell._open_export()

        assert page.dialogs
        dialog = page.dialogs[0]
        assert isinstance(dialog, ft.AlertDialog)
        assert dialog.title.value == "Esporta documento"
    finally:
        shell.conn.close()


def test_toggle_image_generation_persists(tmp_path):
    shell, page, settings = _shell(tmp_path)
    try:
        assert settings.image_generation is True

        shell._toggle_images(SimpleNamespace(control=SimpleNamespace(value=False)))

        assert settings.image_generation is False
        assert page.updates > 0
    finally:
        shell.conn.close()


def test_settings_dialog_offers_maintenance_actions(tmp_path):
    shell, page, _settings = _shell(tmp_path)
    try:
        shell._open_settings(SimpleNamespace())

        dialog = page.dialogs[0]
        labels = [action.content for action in dialog.actions]
        assert "Retention" in labels
        assert "Backup" in labels
        assert "Compatta" in labels
        rows = [
            control
            for control in dialog.content.controls
            if isinstance(control, ft.Row)
            and control.controls
            and isinstance(control.controls[0], ft.Text)
        ]
        assert {"Spazio", "Log"} <= {row.controls[0].value for row in rows}
        assert "database" in shell._stats_text()
    finally:
        shell.conn.close()


def test_backup_action_creates_a_zip_in_exports(tmp_path):
    shell, page, _settings = _shell(tmp_path)
    try:
        shell._create_backup(SimpleNamespace())

        backups = list(shell.paths.exports.glob("backup-*.zip"))
        assert len(backups) == 1
        assert backups[0].stat().st_size > 0
        assert page.dialogs[-1].title.value == "Backup creato"
    finally:
        shell.conn.close()


def test_retention_and_compaction_show_results(tmp_path):
    shell, page, _settings = _shell(tmp_path)
    try:
        shell._apply_retention(SimpleNamespace())
        assert page.dialogs[-1].title.value == "Retention applicata"

        shell._compact_database(SimpleNamespace())
        assert page.dialogs[-1].title.value == "Database compattato"
    finally:
        shell.conn.close()
