"""Editor: sezioni collassabili, blocchi lazy, indice, segnalibri, focus."""

from __future__ import annotations

import asyncio

import flet as ft

from ..config import AppPaths
from ..context import TextRange
from ..editor import EditorState, OutlineEntry, SectionNode
from ..importer import (
    SUPPORTED_EXTENSIONS,
    ImportFailure,
    apply_import,
    read_document,
)
from ..repo import ValidationError
from . import theme

AUTOSAVE_TICK = 0.25
INDEX_WIDTH = 280


class EditorView:
    def __init__(
        self,
        page: ft.Page,
        paths: AppPaths,
        state: EditorState | None,
        on_project_change=None,
        on_context_change=None,
    ) -> None:
        self.page = page
        self.paths = paths
        self.state = state
        self.on_project_change = on_project_change
        self.on_context_change = on_context_change
        self.body = ft.Column(
            expand=True, scroll=ft.ScrollMode.AUTO, spacing=6
        )
        self.status = ft.Text("", size=11, color=theme.MUTED)
        self.project_label = ft.Text("", size=13, weight=ft.FontWeight.W_600)
        self.document_label = ft.Text("", size=11, color=theme.MUTED)
        self.selection_label = ft.Text("", size=11, color=theme.ACCENT)
        self.focus_label = ft.Text("", size=12, color=theme.ACCENT)
        self.title_block = ft.Column(
            spacing=0, controls=[self.project_label, self.document_label]
        )
        self.index_panel = ft.Container(
            width=INDEX_WIDTH,
            visible=False,
            bgcolor=theme.PANEL_ALT,
            border=ft.Border.only(left=ft.BorderSide(1, theme.BORDER)),
            padding=ft.Padding.only(left=8, right=8, top=10, bottom=10),
        )
        self.work_area = ft.Row(
            expand=True,
            spacing=0,
            controls=[
                ft.Container(expand=True, content=self.body),
                self.index_panel,
            ],
        )
        self.focus_banner = ft.Container(
            visible=False,
            padding=ft.Padding.only(left=6, right=6, top=2, bottom=6),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.CENTER_FOCUS_STRONG, size=16,
                            color=theme.ACCENT),
                    self.focus_label,
                    ft.Container(expand=True),
                    ft.TextButton(
                        "Esci dal focus",
                        icon=ft.Icons.FULLSCREEN_EXIT,
                        on_click=lambda _: self.exit_focus(),
                    ),
                ],
            ),
        )
        self.section_button = ft.Button(
            "Sezione",
            icon=ft.Icons.PLAYLIST_ADD,
            on_click=lambda _: self._add_section_dialog(None),
            disabled=self.state is None or not self.state.is_open,
        )
        self.actions = self._actions_row()
        self.index_icon = ft.IconButton(
            icon=ft.Icons.TOC,
            tooltip="Indice e segnalibri",
            icon_color=theme.MUTED,
            on_click=lambda _: self.toggle_index(),
        )
        self.focus_icon = ft.IconButton(
            icon=ft.Icons.CENTER_FOCUS_WEAK,
            tooltip="Modalità focus",
            icon_color=theme.MUTED,
            on_click=lambda _: self.toggle_focus(),
        )
        self.block_rows: dict[str, ft.Container] = {}
        self.block_icons: dict[str, ft.IconButton] = {}
        self.block_fields: dict[str, ft.TextField] = {}
        self.chip_bar = ft.Row(
            visible=False,
            spacing=0,
            controls=[
                ft.Container(
                    padding=ft.Padding.only(left=10, right=2, top=2, bottom=2),
                    border_radius=16,
                    bgcolor=theme.PANEL_ALT,
                    content=ft.Row(
                        spacing=6,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(
                                ft.Icons.LABEL_OUTLINE,
                                size=14,
                                color=theme.ACCENT,
                            ),
                            self.selection_label,
                            ft.IconButton(
                                icon=ft.Icons.CLOSE,
                                icon_size=13,
                                tooltip="Rimuovi selezione",
                                icon_color=theme.MUTED,
                                on_click=lambda _: self.clear_context(),
                            ),
                        ],
                    ),
                )
            ],
        )
        self.index_open = False
        self.focus_mode = False
        self.focused_section_id: str | None = None
        self._dirty = False
        self._closed = False
        self._started = False
        self._ctrl_down = False
        self._shift_down = False

    # --- composizione ---------------------------------------------------

    def build(self) -> ft.Control:
        if not self._started:
            self._started = True
            self.page.run_task(self._autosave_loop)
        if self.focus_mode and self.focused_section_id:
            self.jump_to(self.focused_section_id)
        self._sync_header()
        self._sync_chrome()
        self._sync_context()
        self._refresh_body()
        return ft.Container(
            expand=True,
            padding=ft.Padding.only(left=18, right=18, top=12, bottom=0),
            content=ft.Column(
                expand=True,
                spacing=8,
                controls=[
                    self._header(),
                    ft.Container(height=1, bgcolor=theme.BORDER),
                    self.actions,
                    self.focus_banner,
                    self.chip_bar,
                    self.work_area,
                ],
            ),
        )

    def refresh(self, *, notify: bool = True) -> None:
        """Ricarica l'editor dopo una modifica esterna (proposta applicata)."""
        self._sync_header()
        self._sync_chrome()
        self._refresh_body()
        self._sync_index()
        if notify:
            self.page.update()

    def _header(self) -> ft.Control:
        return ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.EDIT_NOTE, size=20, color=theme.ACCENT),
                self.title_block,
                ft.Container(expand=True),
                self.status,
                ft.IconButton(
                    icon=ft.Icons.SAVE,
                    tooltip="Salva ora (Ctrl+S)",
                    icon_color=theme.MUTED,
                    on_click=lambda _: self.save_now(),
                ),
                self.index_icon,
                self.focus_icon,
            ],
        )

    def _actions_row(self) -> ft.Control:
        return ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.TextButton(
                    "Progetti",
                    icon=ft.Icons.FOLDER_OPEN,
                    on_click=self._open_projects_dialog,
                ),
                ft.TextButton(
                    "Nuovo progetto",
                    icon=ft.Icons.ADD,
                    on_click=self._new_project_dialog,
                ),
                self.section_button,
                ft.TextButton(
                    "Importa",
                    icon=ft.Icons.UPLOAD_FILE,
                    on_click=self._import_clicked,
                ),
                ft.Container(width=10),
                ft.IconButton(
                    icon=ft.Icons.COMPRESS,
                    tooltip="Collassa tutto",
                    icon_size=18,
                    icon_color=theme.MUTED,
                    on_click=lambda _: self.collapse_all(),
                ),
                ft.IconButton(
                    icon=ft.Icons.EXPAND,
                    tooltip="Espandi tutto",
                    icon_size=18,
                    icon_color=theme.MUTED,
                    on_click=lambda _: self.expand_all(),
                ),
                ft.Container(expand=True),
                ft.Text("Ctrl+S salva", size=10, color=theme.BORDER),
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
        self._sync_status()
        self.section_button.disabled = self.state is None or not self.state.is_open
        if self.on_project_change is not None:
            name = (
                self.state.project.name
                if self.state is not None and self.state.is_open
                else None
            )
            self.on_project_change(name)

    def _sync_status(self) -> None:
        if self.state is None or not self.state.is_open:
            self.status.value = ""
            self.status.color = theme.MUTED
            return
        if self._dirty or self.state.has_pending():
            self.status.value = "Modifiche in sospeso"
            self.status.color = theme.YELLOW
            return
        self.status.value = f"Salvato · {self._revision_info()}"
        self.status.color = theme.MUTED

    def _revision_info(self) -> str:
        if self.state is None or not self.state.is_open:
            return ""
        document_id = self.state.document.id
        count = self.state.repos.revisions.count(document_id)
        latest = self.state.repos.revisions.latest(document_id)
        stamp = _clock(latest.created_at) if latest is not None else ""
        return f"rev {count} · {stamp}" if stamp else f"rev {count}"

    def _sync_chrome(self) -> None:
        open_ = self.state is not None and self.state.is_open
        self.title_block.visible = not self.focus_mode
        self.actions.visible = not self.focus_mode
        self.focus_banner.visible = self.focus_mode
        self.index_panel.visible = self.index_open and open_ and not self.focus_mode
        self.index_icon.icon = ft.Icons.CLOSE if self.index_open else ft.Icons.TOC
        self.index_icon.tooltip = (
            "Chiudi indice" if self.index_open else "Indice e segnalibri"
        )
        self.focus_icon.icon = (
            ft.Icons.CLOSE if self.focus_mode else ft.Icons.CENTER_FOCUS_WEAK
        )
        self.focus_icon.tooltip = (
            "Esci dal focus" if self.focus_mode else "Modalità focus"
        )
        if self.focus_mode:
            title = self._section_title(self.focused_section_id)
            self.focus_label.value = (
                f"Modalità focus · {title}" if title else "Modalità focus"
            )

    def _refresh_body(self) -> None:
        self.body.controls = self._body_controls()
        self._sync_context()
        self._sync_index()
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
        selected = bool(
            self.state is not None and section.id in self.state.context.sections
        )
        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=4, vertical=4),
            border_radius=8,
            bgcolor=(
                ft.Colors.with_opacity(0.16, theme.ACCENT)
                if selected
                else theme.PANEL_ALT
            ),
            content=ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.IconButton(
                        icon=(
                            ft.Icons.EXPAND_MORE
                            if expanded
                            else ft.Icons.CHEVRON_RIGHT
                        ),
                        icon_size=18,
                        tooltip="Collassa" if expanded else "Espandi",
                        icon_color=theme.MUTED,
                        on_click=lambda _, sid=section.id: (
                            self._toggle_section(sid)
                        ),
                    ),
                    ft.Container(
                        expand=True,
                        on_click=lambda _, sid=section.id: (
                            self._section_click(sid)
                        ),
                        content=ft.Text(
                            section.title or "Senza titolo",
                            size=13,
                            weight=ft.FontWeight.W_600,
                        ),
                        tooltip="Clic per selezionare la sezione",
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
                        icon=(
                            ft.Icons.STAR
                            if section.bookmarked
                            else ft.Icons.STAR_BORDER
                        ),
                        icon_size=16,
                        tooltip=(
                            "Rimuovi segnalibro"
                            if section.bookmarked
                            else "Aggiungi segnalibro"
                        ),
                        icon_color=(
                            theme.YELLOW if section.bookmarked else theme.MUTED
                        ),
                        on_click=lambda _, sid=section.id: (
                            self._toggle_bookmark(sid)
                        ),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CENTER_FOCUS_WEAK,
                        icon_size=16,
                        tooltip="Focus su questa sezione",
                        icon_color=theme.MUTED,
                        on_click=lambda _, sid=section.id: self.enter_focus(sid),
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
            on_focus=lambda _, bid=block.id: self._focus_block(bid),
            on_blur=lambda _: self._blur_block(),
            on_selection_change=lambda e, bid=block.id: (
                self._on_selection_change(bid, e)
            ),
            on_change=lambda e, bid=block.id: self._on_text(
                bid, e.control.value, e.control.selection
            ),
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
        self.block_fields[block.id] = field
        return row

    # --- indice ---------------------------------------------------------

    def _sync_index(self) -> None:
        if not self.index_open or self.focus_mode:
            self.index_panel.visible = False
            return
        if self.state is None or not self.state.is_open:
            self.index_panel.visible = False
            return
        self.index_panel.content = self._index_content()
        self.index_panel.visible = True

    def _index_content(self) -> ft.Control:
        assert self.state is not None
        bookmarks = self.state.bookmarks()
        entries = self.state.outline()
        controls: list[ft.Control] = [
            ft.Row(
                spacing=2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("Indice", size=13, weight=ft.FontWeight.W_600),
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=ft.Icons.COMPRESS,
                        icon_size=16,
                        tooltip="Collassa tutto",
                        icon_color=theme.MUTED,
                        on_click=lambda _: self.collapse_all(),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.EXPAND,
                        icon_size=16,
                        tooltip="Espandi tutto",
                        icon_color=theme.MUTED,
                        on_click=lambda _: self.expand_all(),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CLOSE,
                        icon_size=16,
                        tooltip="Chiudi indice",
                        icon_color=theme.MUTED,
                        on_click=lambda _: self.toggle_index(),
                    ),
                ],
            ),
            ft.Container(height=1, bgcolor=theme.BORDER),
        ]
        if bookmarks:
            controls.append(
                ft.Text("Segnalibri", size=11, color=theme.YELLOW)
            )
            controls.extend(
                self._index_row(entry, bookmark_group=True)
                for entry in bookmarks
            )
            controls.append(ft.Container(height=1, bgcolor=theme.BORDER))
        controls.append(ft.Text("Sezioni", size=11, color=theme.MUTED))
        if not entries:
            controls.append(
                ft.Text("Nessuna sezione.", size=11, color=theme.BORDER)
            )
        controls.extend(self._index_row(entry) for entry in entries)
        if not bookmarks:
            controls.append(
                ft.Container(
                    padding=ft.Padding.only(top=8),
                    content=ft.Text(
                        "Nessun segnalibro: usa la stella su una sezione.",
                        size=10,
                        color=theme.BORDER,
                    ),
                )
            )
        return ft.Column(
            scroll=ft.ScrollMode.AUTO, spacing=3, expand=True, controls=controls
        )

    def _index_row(
        self, entry: OutlineEntry, *, bookmark_group: bool = False
    ) -> ft.Control:
        section = entry.section
        focused = section.id == self.focused_section_id
        selected = bool(
            self.state is not None and section.id in self.state.context.sections
        )
        if selected:
            background = ft.Colors.with_opacity(0.16, theme.ACCENT)
        elif focused:
            background = theme.PANEL
        else:
            background = ft.Colors.TRANSPARENT
        return ft.Container(
            padding=ft.Padding.only(
                left=4 + (0 if bookmark_group else entry.depth * 14),
                right=2,
                top=2,
                bottom=2,
            ),
            border_radius=6,
            bgcolor=background,
            on_click=lambda _, sid=section.id: self._index_click(sid),
            content=ft.Row(
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(
                        ft.Icons.STAR
                        if section.bookmarked
                        else ft.Icons.DESCRIPTION_OUTLINED,
                        size=13,
                        color=theme.YELLOW if section.bookmarked else theme.BORDER,
                    ),
                    ft.Container(
                        expand=True,
                        content=ft.Text(
                            section.title or "Senza titolo",
                            size=12,
                            weight=ft.FontWeight.W_500,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            color=theme.ACCENT if focused else theme.TEXT,
                        ),
                    ),
                    ft.IconButton(
                        icon=(
                            ft.Icons.STAR
                            if section.bookmarked
                            else ft.Icons.STAR_BORDER
                        ),
                        icon_size=13,
                        tooltip="Segnalibro",
                        icon_color=(
                            theme.YELLOW if section.bookmarked else theme.MUTED
                        ),
                        on_click=lambda _, sid=section.id: (
                            self._toggle_bookmark(sid)
                        ),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CENTER_FOCUS_WEAK,
                        icon_size=13,
                        tooltip="Focus",
                        icon_color=theme.MUTED,
                        on_click=lambda _, sid=section.id: self.enter_focus(sid),
                    ),
                ],
            ),
        )

    # --- azioni ---------------------------------------------------------

    def _on_text(self, block_id: str, text: str, selection=None) -> None:
        if self.state is None:
            return
        try:
            self.state.set_block_text(block_id, text)
        except ValidationError:
            return
        if selection is not None and getattr(selection, "is_valid", True):
            self.state.update_caret(
                block_id,
                caret=selection.end,
                selection=TextRange.from_offsets(
                    selection.start, selection.end
                ),
            )
        if not self._dirty:
            self._dirty = True
            self.status.value = "Modifiche in sospeso"
            self.status.color = theme.YELLOW
            self.page.update(self.status)

    def _focus_block(self, block_id: str) -> None:
        if self.state is None:
            return
        caret, selection = self._field_selection(self.block_fields.get(block_id))
        try:
            self.state.focus_block(block_id, caret=caret, selection=selection)
        except ValidationError:
            return
        self._sync_context()

    def _blur_block(self) -> None:
        if self.state is None:
            return
        self.state.blur_block()
        self._sync_context()

    def _on_selection_change(self, block_id: str, event) -> None:
        if self.state is None:
            return
        selection = getattr(event, "selection", None)
        if selection is None or not getattr(selection, "is_valid", True):
            return
        self.state.update_caret(
            block_id,
            caret=selection.end,
            selection=TextRange.from_offsets(selection.start, selection.end),
        )
        self._sync_context()

    @staticmethod
    def _field_selection(field: ft.TextField | None) -> tuple[int, TextRange | None]:
        if field is None:
            return 0, None
        selection = field.selection
        if selection is None or not getattr(selection, "is_valid", True):
            return 0, None
        return selection.end, TextRange.from_offsets(
            selection.start, selection.end
        )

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
        self._sync_context()
        self.page.update(self.chip_bar)
        if row is not None:
            self.page.update(row)

    def _sync_context(self) -> None:
        chip = ""
        if self.state is not None and self.state.is_open:
            chip = self.state.context_chip()
        self.selection_label.value = chip
        self.chip_bar.visible = bool(chip)
        if self.on_context_change is not None:
            self.on_context_change()

    def clear_context(self) -> None:
        if self.state is None or not self.state.is_open:
            return
        self.state.clear_selection()
        self._sync_context()
        self._refresh_body()

    def _toggle_section(self, section_id: str) -> None:
        if self.state is None:
            return
        self.state.toggle_section(section_id)
        self._refresh_body()

    def _take_modifiers(self) -> tuple[bool, bool]:
        ctrl, shift = self._ctrl_down, self._shift_down
        self._ctrl_down = False
        self._shift_down = False
        return ctrl, shift

    def _section_click(self, section_id: str) -> None:
        ctrl, shift = self._take_modifiers()
        self._select_section(section_id, toggle=ctrl, extend=shift)

    def _index_click(self, section_id: str) -> None:
        ctrl, shift = self._take_modifiers()
        self._select_section(
            section_id, toggle=ctrl, extend=shift, refresh=False
        )
        if not ctrl and not shift:
            self.jump_to(section_id)

    def _select_section(
        self,
        section_id: str,
        *,
        toggle: bool = False,
        extend: bool = False,
        refresh: bool = True,
    ) -> None:
        if self.state is None or not self.state.is_open:
            return
        try:
            self.state.select_section(
                section_id, toggle=toggle, extend=extend
            )
        except ValidationError:
            return
        self.focused_section_id = section_id
        if refresh:
            self._sync_context()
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

    def collapse_all(self) -> None:
        if self.state is None or not self.state.is_open:
            return
        self.state.collapse_all()
        self._refresh_body()

    def expand_all(self) -> None:
        if self.state is None or not self.state.is_open:
            return
        self.state.expand_all()
        self._refresh_body()

    def toggle_index(self) -> None:
        self.index_open = not self.index_open
        self._sync_chrome()
        self._refresh_body()

    def jump_to(self, section_id: str) -> None:
        """Porta la sezione in vista: espande gli antenati, collassa il resto."""
        if self.state is None or not self.state.is_open:
            return
        try:
            self.state.focus_section(section_id)
        except ValidationError:
            return
        self.focused_section_id = section_id
        self._refresh_body()

    def enter_focus(self, section_id: str | None = None) -> None:
        if self.state is None or not self.state.is_open:
            return
        target = section_id or self.focused_section_id or self._first_section_id()
        if target is None:
            return
        self.jump_to(target)
        self.focused_section_id = target
        self.focus_mode = True
        self._sync_chrome()
        self._refresh_body()

    def exit_focus(self) -> None:
        if not self.focus_mode:
            return
        self.focus_mode = False
        self._sync_chrome()
        self._refresh_body()

    def toggle_focus(self) -> None:
        if self.focus_mode:
            self.exit_focus()
        else:
            self.enter_focus()

    def _toggle_bookmark(self, section_id: str) -> None:
        if self.state is None or not self.state.is_open:
            return
        try:
            self.state.toggle_bookmark(section_id)
        except ValidationError:
            return
        self._refresh_body()

    def save_now(self):
        """Salvataggio esplicito: flush + checkpoint (pulsante o Ctrl+S)."""
        if self.state is None or not self.state.is_open:
            return None
        try:
            revision = self.state.save_now()
        except Exception:
            self.status.value = "Salvataggio non riuscito"
            self.status.color = theme.RED
            self.page.update(self.status)
            return None
        self._dirty = False
        self._sync_status()
        self._sync_index()
        self.page.update(self.status)
        return revision

    def handle_key(self, event) -> bool:
        """Scorciatoie globali: Ctrl+S salva, Esc esce dal focus."""
        key = str(getattr(event, "key", "") or "").lower()
        self._ctrl_down = bool(getattr(event, "ctrl", False))
        self._shift_down = bool(getattr(event, "shift", False))
        if key == "s" and self._ctrl_down:
            self.save_now()
            return True
        if key == "escape" and self.focus_mode:
            self.exit_focus()
            return True
        return False

    def _section_title(self, section_id: str | None) -> str:
        if self.state is None or section_id is None:
            return ""
        section = self.state.repos.sections.get(section_id)
        return section.title if section is not None else ""

    def _first_section_id(self) -> str | None:
        if self.state is None:
            return None
        outline = self.state.outline()
        return outline[0].section.id if outline else None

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
            self.focus_mode = False
            self.focused_section_id = None
            self._sync_header()
            self._sync_chrome()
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
        self.focus_mode = False
        self.focused_section_id = None
        self._sync_header()
        self._sync_chrome()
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

    # --- import ---------------------------------------------------------

    async def _import_clicked(self, _event: ft.Event[ft.Control]) -> None:
        if self.state is None:
            return
        picker = ft.FilePicker()
        services = getattr(self.page, "services", None)
        if services is not None:
            services.append(picker)
            self.page.update()
        files = await picker.pick_files(
            dialog_title="Importa un documento",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=list(SUPPORTED_EXTENSIONS),
        )
        if not files:
            return
        selected = files[0]
        if selected.path is None:
            self._show_import_error("Il file selezionato non è accessibile")
            return
        try:
            result = read_document(selected.path)
        except ImportFailure as exc:
            self._show_import_error(str(exc))
            return
        self._show_import_preview(result)

    def _show_import_preview(self, result) -> None:
        open_ = self.state is not None and self.state.is_open
        controls: list[ft.Control] = [
            ft.Text(_import_summary(result), size=12, color=theme.MUTED),
        ]
        controls.extend(
            ft.Text(line, size=12) for line in result.preview()
        )
        controls.extend(
            ft.Text(warning, size=11, color=theme.YELLOW)
            for warning in result.warnings
        )
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Importa «{result.path.name}»"),
                content=ft.Column(
                    tight=True,
                    spacing=6,
                    width=520,
                    height=360,
                    scroll=ft.ScrollMode.AUTO,
                    controls=controls,
                ),
                actions=[
                    ft.TextButton(
                        "Annulla", on_click=lambda _: self.page.pop_dialog()
                    ),
                    ft.TextButton(
                        "Aggiungi al progetto",
                        icon=ft.Icons.PLAYLIST_ADD,
                        disabled=not open_,
                        on_click=lambda _: self._apply_import(
                            result, "append"
                        ),
                    ),
                    ft.Button(
                        "Nuovo progetto",
                        icon=ft.Icons.ADD,
                        on_click=lambda _: self._apply_import(result, "new"),
                    ),
                ],
            )
        )

    def _apply_import(self, result, mode: str) -> None:
        if self.state is None:
            return
        self.page.pop_dialog()
        try:
            applied = apply_import(self.state, result, self.paths, mode=mode)
        except (ImportFailure, ValidationError, OSError) as exc:
            self._show_import_error(str(exc))
            return
        self._dirty = False
        self.focus_mode = False
        self.focused_section_id = None
        self._sync_header()
        self._sync_chrome()
        self._refresh_body()
        self.status.value = (
            f"Importate {applied.section_count} sezioni da {result.path.name}"
        )
        self.status.color = theme.GREEN
        self.page.update(self.status)

    def _show_import_error(self, message: str) -> None:
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Import non riuscito"),
                content=ft.Text(message, size=12),
                actions=[
                    ft.TextButton(
                        "Chiudi", on_click=lambda _: self.page.pop_dialog()
                    )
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
                self.status.color = theme.RED
                self.page.update(self.status)
                continue
            if not results:
                continue
            if any(result.written or result.revision for result in results):
                self._dirty = False
                self._sync_status()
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


def _clock(iso: str) -> str:
    """Estrae HH:MM locale da un timestamp ISO, senza dipendere dal fuso."""
    if len(iso) < 16:
        return ""
    try:
        from datetime import datetime

        return datetime.fromisoformat(iso).astimezone().strftime("%H:%M")
    except ValueError:
        return iso[11:16]


def _import_summary(result) -> str:
    parts = [result.kind.upper()]
    if result.page_count:
        parts.append(f"{result.page_count} pagine")
    parts.append(f"{result.section_count} sezioni")
    parts.append(f"{result.block_count} blocchi")
    return " · ".join(parts)
