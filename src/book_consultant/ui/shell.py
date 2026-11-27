"""Shell dell'app: rail laterale, area editor, chat collassabile, stato."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

import flet as ft

from ..backup import (
    BackupError,
    compact_database,
    create_backup,
    database_stats,
)
from ..config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_MODEL,
    STANDARD_MODEL,
    AppPaths,
    Settings,
    save_settings,
)
from ..editor import EditorState
from ..keys import key_source
from ..logs import log_event
from . import theme
from .chat import ChatPanel
from .editor import EditorView
from .export import ExportDialog
from .preview import PreviewPanel
from .sources import SourcesPanel

VIEWS = (
    ("editor", "Editor", ft.Icons.EDIT_NOTE),
    ("outline", "Indice", ft.Icons.FORMAT_LIST_NUMBERED),
    ("preview", "Anteprima", ft.Icons.VISIBILITY),
    ("brain", "Second Brain", ft.Icons.PSYCHOLOGY),
    ("sources", "Sorgenti", ft.Icons.FOLDER_OPEN),
)

PLACEHOLDERS = {
    "outline": (
        "Indice e segnalibri",
        "Albero delle sezioni, segnalibri e ricerca nell'indice arrivano con M3b.",
        ft.Icons.FORMAT_LIST_NUMBERED,
    ),
    "preview": (
        "Anteprima",
        "Il pannello di anteprima e il popup a schermo intero arrivano con M3b/M8.",
        ft.Icons.VISIBILITY,
    ),
    "brain": (
        "Second Brain",
        "Ricerca FTS5 e contesto sono pronti nel motore; il pannello "
        "arriva con la chat.",
        ft.Icons.PSYCHOLOGY,
    ),
}


def _short_path(path: Path) -> str:
    try:
        return "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


def _format_bytes(value: int) -> str:
    size = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


class Shell:
    def __init__(
        self,
        page: ft.Page,
        paths: AppPaths,
        settings: Settings,
        db_status: str,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        self.page = page
        self.paths = paths
        self.settings = settings
        self.db_status = db_status
        self.conn = conn
        self.view = "editor"
        self.chat_open = True
        self.main_area = ft.Container(expand=True)
        self.rail: ft.NavigationRail | None = None
        self._controls: dict[str, ft.Control] = {}
        self.project_chip = ft.Text("Nessun progetto aperto", size=12, color=theme.MUTED)
        self.model_label = ft.Text(self.settings.model, size=11, color=theme.MUTED)
        self.privacy_chip = self._privacy_chip()
        state: EditorState | None = None
        if conn is not None:
            try:
                state = EditorState(conn)
            except Exception:  # pragma: no cover - database non leggibile
                state = None
        self.editor_view = EditorView(
            page,
            paths,
            state,
            on_project_change=self._set_project_chip,
            on_context_change=self._sync_chat_context,
        )
        self.chat_panel = ChatPanel(
            page,
            self.editor_view,
            settings,
            on_close=lambda: self._toggle_chat(None),
        )
        self.preview_panel = PreviewPanel(page, self.editor_view, paths)
        self.sources_panel = SourcesPanel(page, self.editor_view)

    def _sync_chat_context(self) -> None:
        chat = getattr(self, "chat_panel", None)
        if chat is not None:
            chat.refresh_context()

    def _set_project_chip(self, name: str | None) -> None:
        self.project_chip.value = name or "Nessun progetto aperto"
        chat = getattr(self, "chat_panel", None)
        if chat is not None:
            chat.on_project_change()

    # --- componenti -----------------------------------------------------

    def _rail(self) -> ft.NavigationRail:
        rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=96,
            bgcolor=theme.PANEL,
            indicator_color=ft.Colors.with_opacity(0.16, theme.ACCENT),
            destinations=[
                ft.NavigationRailDestination(
                    icon=ft.Icon(icon, color=theme.MUTED),
                    selected_icon=ft.Icon(icon, color=theme.ACCENT),
                    label=label,
                )
                for _, label, icon in VIEWS
            ],
            on_change=self._on_view_change,
        )
        self.rail = rail
        return rail

    def _top_bar(self) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=18, vertical=10),
            bgcolor=theme.PANEL,
            border=ft.Border.only(bottom=ft.BorderSide(1, theme.BORDER)),
            content=ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.AUTO_STORIES, color=theme.ACCENT, size=22),
                    ft.Text(APP_NAME, size=15, weight=ft.FontWeight.W_600),
                    ft.Container(
                        content=self.project_chip,
                        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                        bgcolor=theme.PANEL_ALT,
                        border_radius=20,
                    ),
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=(
                            ft.Icons.LIGHT_MODE
                            if self.page.theme_mode == ft.ThemeMode.DARK
                            else ft.Icons.DARK_MODE
                        ),
                        tooltip="Tema chiaro/scuro",
                        icon_color=theme.MUTED,
                        on_click=self._toggle_theme,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CHAT_BUBBLE_OUTLINE,
                        tooltip="Mostra/nascondi chat",
                        icon_color=theme.MUTED,
                        on_click=self._toggle_chat,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.FILE_DOWNLOAD,
                        tooltip="Esporta documento",
                        icon_color=theme.MUTED,
                        on_click=self._open_export,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.SETTINGS_OUTLINED,
                        tooltip="Impostazioni",
                        icon_color=theme.MUTED,
                        on_click=self._open_settings,
                    ),
                ],
            ),
        )

    def _placeholder(self, key: str) -> ft.Control:
        title, detail, icon = PLACEHOLDERS[key]
        return ft.Container(
            expand=True,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
                controls=[
                    ft.Icon(icon, size=42, color=theme.BORDER),
                    ft.Text(title, size=20, weight=ft.FontWeight.W_600),
                    ft.Text(detail, size=13, color=theme.MUTED, text_align=ft.TextAlign.CENTER),
                ],
            ),
        )

    def _privacy_chip(self) -> ft.Control:
        contributor = self.settings.is_contributor_model
        color = theme.YELLOW if contributor else theme.GREEN
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
            bgcolor=ft.Colors.with_opacity(0.16, color),
            border_radius=6,
            content=ft.Text(
                "Contributor" if contributor else "Standard",
                size=10,
                color=color,
            ),
        )

    def _status_bar(self) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=6),
            bgcolor=theme.PANEL,
            border=ft.Border.only(top=ft.BorderSide(1, theme.BORDER)),
            content=ft.Row(
                spacing=14,
                controls=[
                    ft.Row(
                        spacing=6,
                        controls=[
                            ft.Icon(ft.Icons.STORAGE, size=13, color=theme.GREEN),
                            ft.Text(self.db_status, size=11, color=theme.MUTED),
                        ],
                    ),
                    ft.Text(
                        _short_path(self.paths.database), size=11, color=theme.BORDER
                    ),
                    ft.Container(expand=True),
                    ft.Text(
                        f"chiave OpenRouter: {key_source()}",
                        size=11,
                        color=theme.MUTED,
                    ),
                    self.model_label,
                    self.privacy_chip,
                    ft.Text(f"v{APP_VERSION}", size=11, color=theme.BORDER),
                ],
            ),
        )

    # --- azioni ---------------------------------------------------------

    def _on_view_change(self, e: ft.Event[ft.NavigationRail]) -> None:
        index = e.control.selected_index or 0
        self.view = VIEWS[index][0]
        self._render_main()

    def on_key(self, event: ft.KeyboardEvent) -> bool:
        """Scorciatoie globali dell'app, delegate alla vista attiva."""
        if self.view == "editor":
            return self.editor_view.handle_key(event)
        return False

    def _render_main(self) -> None:
        if self.view == "editor":
            if "editor" not in self._controls:
                self._controls["editor"] = self.editor_view.build()
            self.main_area.content = self._controls["editor"]
        elif self.view == "preview":
            self.main_area.content = self.preview_panel.build()
        elif self.view == "sources":
            self.main_area.content = self.sources_panel.build()
        else:
            if self.view not in self._controls:
                self._controls[self.view] = self._placeholder(self.view)
            self.main_area.content = self._controls[self.view]
        self.page.update()

    def on_disconnect(self, _event: ft.Event[ft.Control] | None = None) -> None:
        """Chiusura finestra: flush, checkpoint, brain.json, connessione."""
        try:
            self.chat_panel.dispose()
            self.editor_view.dispose()
        finally:
            if self.conn is not None:
                self.conn.close()
                self.conn = None

    def on_mounted(self) -> None:
        """Chiamato dopo ``page.add``: sblocca gli aggiornamenti della chat."""
        self.chat_panel.mount()

    def _toggle_chat(self, e: ft.Event[ft.Control] | None = None) -> None:
        self.chat_open = not self.chat_open
        self.chat_panel.panel.visible = self.chat_open
        self.page.update()

    def _open_export(self, e: ft.Event[ft.Control] | None = None) -> None:
        state = self.editor_view.state
        if state is None or not state.is_open:
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("Esporta documento"),
                    content=ft.Text(
                        "Apri o crea un progetto prima di esportare."
                    ),
                    actions=[
                        ft.TextButton(
                            "Chiudi",
                            on_click=lambda _: self.page.pop_dialog(),
                        )
                    ],
                )
            )
            return
        ExportDialog(self.page, self.editor_view, self.paths).show()

    def _open_settings(self, e: ft.Event[ft.Control]) -> None:
        contributor = self.settings.is_contributor_model
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Impostazioni"),
                content=ft.Column(
                    spacing=10,
                    tight=True,
                    controls=[
                        self._settings_row("Modello testo", self.settings.model),
                        self._settings_row("Modello immagini", self.settings.image_model),
                        self._settings_row("Tema", self.settings.theme_mode),
                        self._settings_row("Chiave", key_source()),
                        self._settings_row("Dati", str(self.paths.root)),
                        self._settings_row("Database", self.db_status),
                        self._settings_row("Spazio", self._stats_text()),
                        self._settings_row("Log", str(self.paths.logs)),
                        ft.Row(
                            controls=[
                                ft.Text(
                                    "Ricerca web",
                                    size=12,
                                    color=theme.MUTED,
                                    width=120,
                                ),
                                ft.Switch(
                                    value=self.settings.web_enabled,
                                    on_change=self._toggle_web,
                                ),
                                ft.Text(
                                    "DuckDuckGo, senza chiave",
                                    size=11,
                                    color=theme.MUTED,
                                    expand=True,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Row(
                            controls=[
                                ft.Text(
                                    "Generazione figure",
                                    size=12,
                                    color=theme.MUTED,
                                    width=120,
                                ),
                                ft.Switch(
                                    value=self.settings.image_generation,
                                    on_change=self._toggle_images,
                                ),
                                ft.Text(
                                    self.settings.image_model,
                                    size=11,
                                    color=theme.MUTED,
                                    expand=True,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Text(
                            "La ricerca web legge solo pagine pubbliche con "
                            "protezioni SSRF, rispetta robots.txt e non salva "
                            "nulla fuori dalla nota approvata.",
                            size=11,
                            color=theme.MUTED,
                        ),
                        ft.Text(
                            "Il tier Contributor può usare prompt e output per "
                            "migliorare i prodotti Meta. Il cambio è immediato: "
                            "la chat usa il modello scelto dal prossimo messaggio.",
                            size=11,
                            color=theme.YELLOW if contributor else theme.MUTED,
                        ),
                    ],
                ),
                actions=[
                    ft.TextButton(
                        "Retention",
                        on_click=self._apply_retention,
                    ),
                    ft.TextButton(
                        "Backup",
                        on_click=self._create_backup,
                    ),
                    ft.TextButton(
                        "Compatta",
                        on_click=self._compact_database,
                    ),
                    ft.TextButton(
                        "Chiudi",
                        on_click=lambda _: self.page.pop_dialog(),
                    ),
                    ft.Button(
                        "Passa al modello standard"
                        if contributor
                        else "Usa il modello Contributor",
                        on_click=lambda _: self._apply_model(
                            STANDARD_MODEL if contributor else DEFAULT_MODEL
                        ),
                    ),
                ],
            )
        )

    def _toggle_web(self, e: ft.Event[ft.Switch]) -> None:
        self.settings.web_enabled = bool(e.control.value)
        save_settings(self.paths, self.settings)
        log_event(logging.INFO, "ricerca web", enabled=self.settings.web_enabled)
        self.chat_panel.reload_provider()
        self.page.update()

    def _toggle_images(self, e: ft.Event[ft.Switch]) -> None:
        self.settings.image_generation = bool(e.control.value)
        save_settings(self.paths, self.settings)
        log_event(
            logging.INFO,
            "generazione figure",
            enabled=self.settings.image_generation,
        )
        self.page.update()

    def _apply_model(self, model: str) -> None:
        self.settings.model = model
        save_settings(self.paths, self.settings)
        log_event(logging.INFO, "modello cambiato", model=model)
        self.model_label.value = model
        contributor = self.settings.is_contributor_model
        color = theme.YELLOW if contributor else theme.GREEN
        self.privacy_chip.bgcolor = ft.Colors.with_opacity(0.16, color)
        self.privacy_chip.content = ft.Text(
            "Contributor" if contributor else "Standard",
            size=10,
            color=color,
        )
        self.chat_panel.reload_provider()
        self.page.pop_dialog()
        self.page.update()

    def _settings_row(self, label: str, value: str) -> ft.Control:
        return ft.Row(
            controls=[
                ft.Text(label, size=12, color=theme.MUTED, width=120),
                ft.Text(value, size=12, selectable=True),
            ]
        )

    # --- manutenzione ---------------------------------------------------

    def _stats_text(self) -> str:
        try:
            stats = database_stats(self.paths, self.conn)
        except Exception:
            return "non disponibile"
        return (
            f"{_format_bytes(stats.database_bytes)} database · "
            f"{stats.revision_count} revisioni "
            f"({_format_bytes(stats.revision_bytes)}) · "
            f"asset {_format_bytes(stats.asset_bytes)}"
        )

    def _show_info(self, title: str, body: str) -> None:
        self.page.pop_dialog()
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(title),
                content=ft.Text(body, selectable=True),
                actions=[
                    ft.TextButton(
                        "Chiudi",
                        on_click=lambda _: self.page.pop_dialog(),
                    )
                ],
            )
        )
        self.page.update()

    def _apply_retention(self, _event: ft.Event[ft.Control]) -> None:
        state = self.editor_view.state
        self.page.pop_dialog()
        if state is None or not state.is_open:
            self._show_info(
                "Retention", "Apri un progetto prima di applicare la retention."
            )
            return
        try:
            result = state.versioning.prune()
        except Exception as exc:
            self._show_info(
                "Retention non applicata",
                f"Il diradamento non è riuscito ({type(exc).__name__}).",
            )
            return
        log_event(
            logging.INFO,
            "retention applicata",
            deleted=result.deleted,
            freed=result.bytes_freed,
            remaining=result.remaining,
        )
        self._show_info(
            "Retention applicata",
            f"Rimosse {result.deleted} revisioni, liberati "
            f"{_format_bytes(result.bytes_freed)}. Restano "
            f"{result.remaining} revisioni "
            f"({_format_bytes(result.remaining_bytes)}).",
        )

    def _create_backup(self, _event: ft.Event[ft.Control]) -> None:
        self.page.pop_dialog()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = self.paths.exports / f"backup-{stamp}.zip"
        try:
            result = create_backup(self.paths, destination)
        except BackupError as exc:
            self._show_info("Backup non creato", str(exc))
            return
        except Exception as exc:
            self._show_info(
                "Backup non creato",
                f"Errore durante il backup ({type(exc).__name__}).",
            )
            return
        log_event(
            logging.INFO,
            "backup creato",
            path=str(result.path),
            bytes=result.bytes_written,
            entries=result.entries,
        )
        self._show_info(
            "Backup creato",
            f"{result.path}\n{_format_bytes(result.bytes_written)} · "
            f"{result.entries} file · schema {result.schema_version}",
        )

    def _compact_database(self, _event: ft.Event[ft.Control]) -> None:
        self.page.pop_dialog()
        if self.conn is None:
            self._show_info(
                "Compattazione", "Il database non è aperto."
            )
            return
        try:
            before = database_stats(self.paths, self.conn).database_bytes
            after = compact_database(self.paths, self.conn)
        except BackupError as exc:
            self._show_info("Compattazione non riuscita", str(exc))
            return
        except Exception as exc:
            self._show_info(
                "Compattazione non riuscita",
                f"Errore durante la compattazione "
                f"({type(exc).__name__}).",
            )
            return
        log_event(logging.INFO, "database compattato", before=before, after=after)
        self._show_info(
            "Database compattato",
            f"Da {_format_bytes(before)} a {_format_bytes(after)} "
            f"({_format_bytes(max(0, before - after))} liberati).",
        )

    def _toggle_theme(self, e: ft.Event[ft.Control]) -> None:
        dark = self.page.theme_mode != ft.ThemeMode.DARK
        self.page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
        self.settings.theme_mode = "dark" if dark else "light"
        save_settings(self.paths, self.settings)
        e.control.icon = ft.Icons.DARK_MODE if dark else ft.Icons.LIGHT_MODE
        self.page.update()

    # --- composizione ----------------------------------------------------

    def build(self) -> ft.Control:
        header = ft.Row(
            spacing=0,
            expand=True,
            controls=[
                self._rail(),
                ft.VerticalDivider(width=1, color=theme.BORDER),
                ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[
                        self._top_bar(),
                        ft.Row(
                            expand=True,
                            spacing=0,
                            controls=[
                                self.main_area,
                                self.chat_panel.build(),
                            ],
                        ),
                        self._status_bar(),
                    ],
                ),
            ],
        )
        self._render_main()
        return ft.Container(expand=True, bgcolor=theme.BG, content=header)
