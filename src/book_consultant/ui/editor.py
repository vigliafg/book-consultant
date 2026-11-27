"""Editor: sezioni collassabili, blocchi costruiti in modo lazy, selezione."""

from __future__ import annotations

import asyncio

import flet as ft

from ..config import AppPaths
from ..editor import EditorState, SectionNode
from ..repo import ValidationError
from . import theme

AUTOSAVE_TICK = 0.25


class EditorView:
    def __init__(
        self,
        page: ft.Page,
        paths: AppPaths,
        state: EditorState | None,
        on_project_change=None,
    ) -> None:
        self.page = page
        self.paths = paths
        self.state = state
        self.on_project_change = on_project_change
        self.body = ft.Column(
            expand=True, scroll=ft.ScrollMode.AUTO, spacing=6
        )
        self.status = ft.Text("", size=11, color=theme.MUTED)
        self.project_label = ft.Text("", size=13, weight=ft.FontWeight.W_600)
        self.document_label = ft.Text("", size=11, color=theme.MUTED)
        self.selection_label = ft.Text("", size=11, color=theme.ACCENT)
        self.block_rows: dict[str, ft.Container] = {}
        self.block_icons: dict[str, ft.IconButton] = {}
        self._dirty = False
        self._closed = False
        self._started = False

    # --- composizione ---------------------------------------------------

    def build(self) -> ft.Control:
        if not self._started:
            self._started = True
            self.page.run_task(self._autosave_loop)
        self._sync_header()
        self._refresh_body()
        return ft.Container(
            expand=True,
            padding=ft.Padding.only(left=18, right=18, top=12, bottom=0),
            content=ft.Column(
                expand=True,
                spacing=8,
                controls=[
                    self._toolbar(),
                    ft.Container(height=1, bgcolor=theme.BORDER),
                    self.body,
                ],
            ),
        )

    def _toolbar(self) -> ft.Control:
        return ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.EDIT_NOTE, size=20, color=theme.ACCENT),
                ft.Column(
                    spacing=0,
                    controls=[self.project_label, self.document_label],
                ),
                ft.Container(expand=True),
                self.selection_label,
                self.status,
                ft.OutlinedButton(
                    "Progetti",
                    icon=ft.Icons.FOLDER_OPEN,
                    on_click=self._open_projects_dialog,
                ),
                ft.Button(
                    "Nuovo progetto",
                    icon=ft.Icons.ADD,
                    on_click=self._new_project_dialog,
                ),
                ft.Button(
                    "Sezione",
                    icon=ft.Icons.PLAYLIST_ADD,
                    on_click=lambda _: self._add_section_dialog(None),
                    disabled=self.state is None or not self.state.is_open,
                ),
            ],
        )

    def _sync_header(self) -> None:
        if self.state is None or not self.state.is_open:
            self.project_label.value = "Nessun progetto aperto"
            self.document_label.value = "Crea un progetto per iniziare"
        else:
            self.project_label.value = self.state.project.name
            self.document_label.value = (
                f"{self.state.document.title} · "
                f"{self.state.repos.sections.count_for_document(self.state.document.id)}"
                " sezioni"
            )
        self.status.value = "Salvato" if not self._dirty else "Modifiche in sospeso"
        if self.on_project_change is not None:
            name = (
                self.state.project.name
                if self.state is not None and self.state.is_open
                else None
            )
            self.on_project_change(name)

    def _refresh_body(self) -> None:
        self.body.controls = self._body_controls()
        if self._started:
            self.page.update()

    def _body_controls(self) -> list[ft.Control]:
        if self.state is None or not self.state.is_open:
            return [self._welcome()]
        controls: list[ft.Control] = [
            self._section_control(node, 0) for node in self.state.tree()
        ]
        controls.append(
            ft.Container(
                padding=ft.Padding.only(left=4, top=10, bottom=24),
                content=ft.TextButton(
                    "Aggiungi sezione",
                    icon=ft.Icons.ADD,
                    on_click=lambda _: self._add_section_dialog(None),
                ),
            )
        )
        return controls

    def _welcome(self) -> ft.Control:
        return ft.Container(
            expand=True,
            padding=ft.Padding.only(top=60),
            alignment=ft.Alignment.TOP_CENTER,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=14,
                controls=[
                    ft.Icon(ft.Icons.AUTO_STORIES, size=44, color=theme.ACCENT),
                    ft.Text(
                        "Benvenuto in Book Consultant",
                        size=24,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Text(
                        "Crea un progetto per aprire l'editor: sezioni "
                        "collassabili, blocchi modificabili e salvataggio "
                        "automatico.",
                        size=13,
                        color=theme.MUTED,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Button(
                        "Crea il primo progetto",
                        icon=ft.Icons.ADD,
                        on_click=self._new_project_dialog,
                    ),
                ],
            ),
        )

    def _section_control(self, node: SectionNode, depth: int) -> ft.Control:
        section = node.section
        expanded = not section.collapsed
        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            border_radius=8,
            bgcolor=theme.PANEL_ALT,
            on_click=lambda _, sid=section.id: self._toggle_section(sid),
            content=ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(
                        (
                            ft.Icons.EXPAND_MORE
                            if expanded
                            else ft.Icons.CHEVRON_RIGHT
                        ),
                        size=18,
                        color=theme.MUTED,
                    ),
                    ft.Container(
                        expand=True,
                        content=ft.Text(
                            section.title or "Senza titolo",
                            size=13,
                            weight=ft.FontWeight.W_600,
                        ),
                    ),
                    ft.Text(
                        (
                            f"{node.block_count} blocco"
                            if node.block_count == 1
                            else f"{node.block_count} blocchi"
                        ),
                        size=10,
                        color=theme.BORDER,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.ADD,
                        icon_size=16,
                        tooltip="Aggiungi blocco",
                        icon_color=theme.MUTED,
                        on_click=lambda _, sid=section.id: self._add_block(sid),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.SUBDIRECTORY_ARROW_RIGHT,
                        icon_size=16,
                        tooltip="Aggiungi sottosezione",
                        icon_color=theme.MUTED,
                        on_click=lambda _, sid=section.id: (
                            self._add_section_dialog(sid)
                        ),
                    ),
                ],
            ),
        )
        controls: list[ft.Control] = [header]
        if expanded:
            blocks = self.state.blocks(section.id) if self.state else []
            controls.append(
                ft.Column(
                    spacing=2,
                    controls=[self._block_control(block) for block in blocks],
                )
            )
            if not blocks:
                controls.append(
                    ft.Text(
                        "Nessun blocco: aggiungine uno con +.",
                        size=11,
                        color=theme.BORDER,
                    )
                )
        for child in node.children:
            controls.append(self._section_control(child, depth + 1))
        return ft.Container(
            margin=ft.Margin.only(left=depth * 18, top=3, bottom=3),
            content=ft.Column(spacing=2, controls=controls),
        )

    def _block_control(self, block) -> ft.Control:
        selected = bool(self.state and block.id in self.state.selection)
        field = ft.TextField(
            value=block.text,
            multiline=True,
            min_lines=1,
            max_lines=24,
            border=ft.NoInputBorder(),
            filled=False,
            bgcolor=ft.Colors.TRANSPARENT,
            text_size=13,
            content_padding=ft.Padding.symmetric(horizontal=4, vertical=6),
            hint_text="Scrivi…",
            on_change=lambda e, bid=block.id: self._on_text(bid, e.control.value),
        )
        icon = ft.IconButton(
            icon=(
                ft.Icons.CHECK_CIRCLE_OUTLINE
                if selected
                else ft.Icons.RADIO_BUTTON_UNCHECKED
            ),
            icon_size=16,
            icon_color=theme.ACCENT if selected else theme.BORDER,
            tooltip="Seleziona blocco",
            on_click=lambda _, bid=block.id: self._toggle_block(bid),
        )
        row = ft.Container(
            padding=ft.Padding.only(left=4, right=6, top=1, bottom=1),
            border=ft.Border.all(
                1, theme.ACCENT if selected else ft.Colors.TRANSPARENT
            ),
            border_radius=8,
            content=ft.Row(
                spacing=2,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    icon,
                    ft.Container(expand=True, content=field),
                ],
            ),
        )
        self.block_rows[block.id] = row
        self.block_icons[block.id] = icon
        return row

    # --- azioni ---------------------------------------------------------

    def _on_text(self, block_id: str, text: str) -> None:
        if self.state is None:
            return
        try:
            self.state.set_block_text(block_id, text)
        except ValidationError:
            return
        if not self._dirty:
            self._dirty = True
            self.status.value = "Modifiche in sospeso"
            self.page.update(self.status)

    def _toggle_block(self, block_id: str) -> None:
        if self.state is None:
            return
        selected = self.state.toggle_block(block_id)
        row = self.block_rows.get(block_id)
        icon = self.block_icons.get(block_id)
        if row is not None:
            row.border = ft.Border.all(
                1, theme.ACCENT if selected else ft.Colors.TRANSPARENT
            )
        if icon is not None:
            icon.icon = (
                ft.Icons.CHECK_CIRCLE_OUTLINE
                if selected
                else ft.Icons.RADIO_BUTTON_UNCHECKED
            )
            icon.icon_color = theme.ACCENT if selected else theme.BORDER
        self._sync_selection()
        if row is not None:
            self.page.update(row)

    def _sync_selection(self) -> None:
        count = len(self.state.selection) if self.state else 0
        if count == 1:
            self.selection_label.value = "1 blocco selezionato"
        elif count > 1:
            self.selection_label.value = f"{count} blocchi selezionati"
        else:
            self.selection_label.value = ""
        self.page.update(self.selection_label)

    def _toggle_section(self, section_id: str) -> None:
        if self.state is None:
            return
        self.state.toggle_section(section_id)
        self._refresh_body()

    def _add_block(self, section_id: str) -> None:
        if self.state is None:
            return
        self.state.add_block(section_id)
        section = self.state.repos.sections.require(section_id)
        if section.collapsed:
            self.state.toggle_section(section_id)
        self._refresh_body()

    def _add_section(self, title: str, parent_id: str | None) -> None:
        if self.state is None:
            return
        self.state.add_section(title, parent_id)
        self._refresh_body()

    # --- dialoghi -------------------------------------------------------

    def _new_project_dialog(self, _event: ft.Event[ft.Control] | None = None) -> None:
        name = ft.TextField(label="Nome del progetto", autofocus=True)
        author = ft.TextField(label="Autore (facoltativo)")
        error = ft.Text("", size=11, color=theme.RED)

        def create(_event: ft.Event[ft.Control]) -> None:
            if self.state is None:
                return
            try:
                self.state = EditorState.create(
                    self.state.conn, name.value or "", author.value or ""
                )
            except ValidationError as exc:
                error.value = str(exc)
                self.page.update(error)
                return
            self.page.pop_dialog()
            self._dirty = False
            self._sync_header()
            self._refresh_body()

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Nuovo progetto"),
                content=ft.Column(
                    tight=True,
                    spacing=10,
                    width=360,
                    controls=[name, author, error],
                ),
                actions=[
                    ft.TextButton(
                        "Annulla", on_click=lambda _: self.page.pop_dialog()
                    ),
                    ft.Button("Crea", icon=ft.Icons.CHECK, on_click=create),
                ],
            )
        )

    def _open_projects_dialog(self, _event: ft.Event[ft.Control]) -> None:
        if self.state is None:
            return
        projects = self.state.repos.projects.list()
        if not projects:
            self._new_project_dialog()
            return
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Progetti"),
                content=ft.Column(
                    tight=True,
                    spacing=4,
                    width=380,
                    controls=[
                        ft.TextButton(
                            project.name,
                            icon=ft.Icons.MENU_BOOK,
                            on_click=lambda _, pid=project.id: (
                                self._switch_project(pid)
                            ),
                        )
                        for project in projects
                    ],
                ),
                actions=[
                    ft.TextButton(
                        "Chiudi", on_click=lambda _: self.page.pop_dialog()
                    )
                ],
            )
        )

    def _switch_project(self, project_id: str) -> None:
        if self.state is None:
            return
        self.page.pop_dialog()
        self.state.flush()
        self.state.open(project_id)
        self._dirty = False
        self._sync_header()
        self._refresh_body()

    def _add_section_dialog(self, parent_id: str | None) -> None:
        if self.state is None or not self.state.is_open:
            return
        title = ft.TextField(label="Titolo della sezione", autofocus=True)

        def create(_event: ft.Event[ft.Control]) -> None:
            self.page.pop_dialog()
            self._add_section(title.value or "", parent_id)

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(
                    "Nuova sottosezione" if parent_id else "Nuova sezione"
                ),
                content=ft.Column(
                    tight=True, spacing=10, width=360, controls=[title]
                ),
                actions=[
                    ft.TextButton(
                        "Annulla", on_click=lambda _: self.page.pop_dialog()
                    ),
                    ft.Button("Crea", icon=ft.Icons.CHECK, on_click=create),
                ],
            )
        )

    # --- autosave -------------------------------------------------------

    async def _autosave_loop(self) -> None:
        while not self._closed:
            await asyncio.sleep(AUTOSAVE_TICK)
            if self.state is None:
                continue
            try:
                results = self.state.versioning.flush_due()
            except Exception:
                self.status.value = "Salvataggio non riuscito"
                self.page.update(self.status)
                continue
            if results and self._dirty:
                self._dirty = False
                self.status.value = "Salvato"
                self.page.update(self.status)

    def dispose(self) -> None:
        """Flush finale, checkpoint e mirror `brain.json` alla chiusura."""
        self._closed = True
        if self.state is None:
            return
        try:
            self.state.versioning.flush_all()
            self.state.checkpoint("Chiusura app")
            self.state.export_brain(self.paths.brain)
        except Exception:  # pragma: no cover - dipende dal filesystem
            pass
