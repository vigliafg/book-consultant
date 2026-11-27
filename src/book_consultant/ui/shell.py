"""Shell dell'app: rail laterale, area editor, chat collassabile, stato."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import flet as ft

from ..config import APP_NAME, APP_VERSION, AppPaths, Settings, save_settings
from ..editor import EditorState
from ..keys import key_source
from . import theme
from .editor import EditorView

AGENTS = (
    ("Ricercatore", "Cerca fonti e legge i documenti", ft.Icons.TRAVEL_EXPLORE),
    ("Integratore", "Costruisce e rivede la struttura", ft.Icons.ACCOUNT_TREE),
    ("Rifinitore", "Semplifica, espande, dettaglia", ft.Icons.TUNE),
    ("Illustratore", "Tabelle, immagini, diagrammi", ft.Icons.PALETTE),
    ("Editore", "Coerenza globale e versione finale", ft.Icons.MENU_BOOK),
)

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
    "sources": (
        "Sorgenti",
        "Import PDF/DOCX/MD/TXT/HTML e note di ricerca arrivano con M4 e M9.",
        ft.Icons.FOLDER_OPEN,
    ),
}


def _short_path(path: Path) -> str:
    try:
        return "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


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
        self.chat_panel = self._build_chat_panel()
        self.rail: ft.NavigationRail | None = None
        self._controls: dict[str, ft.Control] = {}
        self.project_chip = ft.Text("Nessun progetto aperto", size=12, color=theme.MUTED)
        state: EditorState | None = None
        if conn is not None:
            try:
                state = EditorState(conn)
            except Exception:  # pragma: no cover - database non leggibile
                state = None
        self.editor_view = EditorView(
            page, paths, state, on_project_change=self._set_project_chip
        )

    def _set_project_chip(self, name: str | None) -> None:
        self.project_chip.value = name or "Nessun progetto aperto"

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

    def _build_chat_panel(self) -> ft.Control:
        return ft.Container(
            width=360,
            bgcolor=theme.PANEL,
            border=ft.Border.only(left=ft.BorderSide(1, theme.BORDER)),
            content=ft.Column(
                spacing=0,
                controls=[
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                        content=ft.Row(
                            controls=[
                                ft.Text("Chat", size=14, weight=ft.FontWeight.W_600),
                                ft.Container(expand=True),
                                ft.IconButton(
                                    icon=ft.Icons.CLOSE,
                                    icon_size=16,
                                    tooltip="Chiudi chat",
                                    on_click=self._toggle_chat,
                                ),
                            ]
                        ),
                    ),
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=12),
                        content=ft.Column(
                            spacing=6,
                            controls=[
                                ft.Text(
                                    "Personalità", size=11, color=theme.MUTED
                                ),
                                *[
                                    self._agent_row(name, detail, icon)
                                    for name, detail, icon in AGENTS
                                ],
                            ],
                        ),
                    ),
                    ft.Container(expand=True),
                    ft.Container(
                        padding=12,
                        border=ft.Border.only(top=ft.BorderSide(1, theme.BORDER)),
                        content=ft.TextField(
                            hint_text="La chat arriva con M7",
                            disabled=True,
                            multiline=True,
                            min_lines=2,
                            max_lines=5,
                        ),
                    ),
                ],
            ),
        )

    def _agent_row(self, name: str, detail: str, icon: str) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=6),
            border_radius=8,
            bgcolor=theme.PANEL_ALT,
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(icon, size=16, color=theme.PURPLE),
                    ft.Column(
                        spacing=0,
                        controls=[
                            ft.Text(name, size=12, weight=ft.FontWeight.W_500),
                            ft.Text(detail, size=10, color=theme.MUTED),
                        ],
                    ),
                ],
            ),
        )

    def _status_bar(self) -> ft.Control:
        contributor = self.settings.is_contributor_model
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
                    ft.Text(self.settings.model, size=11, color=theme.MUTED),
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                        bgcolor=ft.Colors.with_opacity(0.16, theme.YELLOW),
                        border_radius=6,
                        content=ft.Text(
                            "Contributor" if contributor else "Standard",
                            size=10,
                            color=theme.YELLOW if contributor else theme.GREEN,
                        ),
                    ),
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
        else:
            if self.view not in self._controls:
                self._controls[self.view] = self._placeholder(self.view)
            self.main_area.content = self._controls[self.view]
        self.page.update()

    def on_disconnect(self, _event: ft.Event[ft.Control] | None = None) -> None:
        """Chiusura finestra: flush, checkpoint, brain.json, connessione."""
        try:
            self.editor_view.dispose()
        finally:
            if self.conn is not None:
                self.conn.close()
                self.conn = None

    def _toggle_chat(self, e: ft.Event[ft.Control] | None = None) -> None:
        self.chat_open = not self.chat_open
        self.chat_panel.visible = self.chat_open
        self.page.update()

    def _open_settings(self, e: ft.Event[ft.Control]) -> None:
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
                        ft.Text(
                            "Il tier Contributor può usare prompt e output per "
                            "migliorare i prodotti Meta. Il passaggio al modello "
                            "standard arriva con M5.",
                            size=11,
                            color=theme.YELLOW,
                        ),
                    ],
                ),
                actions=[ft.TextButton("Chiudi", on_click=lambda _: self.page.pop_dialog())],
            )
        )

    def _settings_row(self, label: str, value: str) -> ft.Control:
        return ft.Row(
            controls=[
                ft.Text(label, size=12, color=theme.MUTED, width=120),
                ft.Text(value, size=12, selectable=True),
            ]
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
                                self.chat_panel,
                            ],
                        ),
                        self._status_bar(),
                    ],
                ),
            ],
        )
        self._render_main()
        return ft.Container(expand=True, bgcolor=theme.BG, content=header)
