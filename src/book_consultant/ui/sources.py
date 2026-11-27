"""Vista Sorgenti: file importati, pagine web e note di ricerca."""

from __future__ import annotations

import flet as ft

from ..editor import EditorState
from ..models import Source
from . import theme
from .editor import EditorView

KIND_STYLE = {
    "research": ("Nota di ricerca", ft.Icons.SCIENCE, theme.GREEN),
    "web": ("Pagina web", ft.Icons.LANGUAGE, theme.ACCENT),
    "pdf": ("PDF", ft.Icons.PICTURE_AS_PDF, theme.RED),
    "docx": ("Documento", ft.Icons.DESCRIPTION, theme.ACCENT),
    "html": ("Pagina HTML", ft.Icons.HTML, theme.ACCENT),
    "markdown": ("Markdown", ft.Icons.ARTICLE, theme.MUTED),
    "text": ("Testo", ft.Icons.NOTES, theme.MUTED),
}


class SourcesPanel:
    def __init__(self, page: ft.Page, editor_view: EditorView) -> None:
        self.page = page
        self.editor_view = editor_view
        self.sources: list[Source] = []
        self.selected_id: str | None = None
        self.status = ft.Text("", size=11, color=theme.MUTED)
        self.list = ft.Column(
            expand=True,
            spacing=6,
            scroll=ft.ScrollMode.AUTO,
            controls=[],
        )
        self.detail = ft.Column(
            expand=True,
            spacing=8,
            scroll=ft.ScrollMode.AUTO,
            controls=[],
        )
        self.panel = self._build_panel()

    @property
    def state(self) -> EditorState | None:
        return self.editor_view.state

    def _build_panel(self) -> ft.Control:
        return ft.Container(
            expand=True,
            padding=ft.Padding.only(left=18, right=18, top=12, bottom=12),
            content=ft.Column(
                expand=True,
                spacing=8,
                controls=[
                    ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.FOLDER_OPEN,
                                size=18,
                                color=theme.ACCENT,
                            ),
                            ft.Text(
                                "Sorgenti",
                                size=15,
                                weight=ft.FontWeight.W_600,
                            ),
                            self.status,
                            ft.Container(expand=True),
                            ft.IconButton(
                                icon=ft.Icons.REFRESH,
                                icon_size=18,
                                tooltip="Aggiorna sorgenti",
                                on_click=lambda _: self.refresh(),
                            ),
                        ]
                    ),
                    ft.Container(height=1, bgcolor=theme.BORDER),
                    ft.Row(
                        expand=True,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[
                            ft.Container(width=380, content=self.list),
                            ft.VerticalDivider(width=1, color=theme.BORDER),
                            ft.Container(expand=True, content=self.detail),
                        ],
                    ),
                ],
            ),
        )

    def build(self) -> ft.Control:
        self.refresh(update=False)
        return self.panel

    # --- dati -----------------------------------------------------------

    def refresh(self, *, update: bool = True) -> None:
        state = self.state
        if state is None or not state.is_open or state.project is None:
            self.sources = []
            self._empty()
        else:
            self.sources = state.repos.sources.list_for_project(state.project.id)
            notes = sum(1 for source in self.sources if source.kind == "research")
            web = sum(1 for source in self.sources if source.kind == "web")
            files = len(self.sources) - notes - web
            self.status.value = (
                f"{notes} note · {web} web · {files} file"
                if self.sources
                else ""
            )
            if not self.sources:
                self._empty()
            else:
                self.list.controls = [
                    self._card(source) for source in self.sources
                ]
                if not any(
                    source.id == self.selected_id for source in self.sources
                ):
                    self.selected_id = self.sources[0].id
                self._render_detail()
        if update:
            self.page.update()

    def _empty(self) -> None:
        self.status.value = ""
        self.selected_id = None
        self.list.controls = [
            ft.Container(
                padding=12,
                content=ft.Text(
                    "Nessuna fonte. Importa un documento oppure chiedi al "
                    "Ricercatore una nota di ricerca.",
                    size=12,
                    color=theme.MUTED,
                ),
            )
        ]
        self.detail.controls = [
            ft.Text(
                "Le fonti importate e le note approvate compaiono qui.",
                size=12,
                color=theme.MUTED,
            )
        ]

    # --- lista ----------------------------------------------------------

    def _card(self, source: Source) -> ft.Control:
        label, icon, color = KIND_STYLE.get(
            source.kind, (source.kind or "Fonte", ft.Icons.INSERT_DRIVE_FILE, theme.MUTED)
        )
        selected = source.id == self.selected_id
        subtitle = _subtitle(source)
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            border_radius=8,
            bgcolor=(
                ft.Colors.with_opacity(0.14, theme.ACCENT)
                if selected
                else theme.PANEL_ALT
            ),
            border=ft.Border.all(1, theme.ACCENT if selected else theme.BORDER),
            on_click=lambda _event, source_id=source.id: self._select(source_id),
            content=ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
                controls=[
                    ft.Icon(icon, size=18, color=color),
                    ft.Column(
                        spacing=2,
                        expand=True,
                        controls=[
                            ft.Text(
                                source.title,
                                size=12,
                                weight=ft.FontWeight.W_600,
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                f"{label} · {subtitle}" if subtitle else label,
                                size=10,
                                color=theme.MUTED,
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                    ),
                ],
            ),
        )

    def _select(self, source_id: str) -> None:
        self.selected_id = source_id
        self.list.controls = [self._card(source) for source in self.sources]
        self._render_detail()
        self.page.update()

    # --- dettaglio ------------------------------------------------------

    def _render_detail(self) -> None:
        source = next(
            (item for item in self.sources if item.id == self.selected_id),
            None,
        )
        if source is None:
            self._empty()
            return
        label, icon, color = KIND_STYLE.get(
            source.kind, (source.kind or "Fonte", ft.Icons.INSERT_DRIVE_FILE, theme.MUTED)
        )
        controls: list[ft.Control] = [
            ft.Row(
                spacing=10,
                controls=[
                    ft.Icon(icon, size=22, color=color),
                    ft.Column(
                        spacing=2,
                        expand=True,
                        controls=[
                            ft.Text(
                                source.title,
                                size=15,
                                weight=ft.FontWeight.W_600,
                            ),
                            ft.Text(
                                f"{label} · {source.status}",
                                size=11,
                                color=theme.MUTED,
                            ),
                        ],
                    ),
                ],
            )
        ]
        if source.kind == "research":
            controls.extend(self._note_detail(source))
        elif source.kind == "web":
            controls.extend(self._web_detail(source))
        else:
            controls.extend(self._file_detail(source))
        self.detail.controls = controls

    def _note_detail(self, source: Source) -> list[ft.Control]:
        metadata = source.metadata
        citations = metadata.get("citations") or []
        info = " · ".join(
            part
            for part in (
                str(metadata.get("model") or ""),
                str(metadata.get("created_at") or source.created_at or ""),
                f"{len(citations)} citazioni" if citations else "",
            )
            if part
        )
        controls: list[ft.Control] = []
        if info:
            controls.append(
                ft.Text(info, size=11, color=theme.MUTED, selectable=True)
            )
        if metadata.get("query"):
            controls.append(
                ft.Text(
                    f"Query: {metadata['query']}",
                    size=11,
                    color=theme.MUTED,
                    selectable=True,
                )
            )
        controls.append(
            ft.Container(
                expand=True,
                content=ft.Markdown(
                    source.extracted_text or "_Nota vuota._",
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                ),
            )
        )
        return controls

    def _web_detail(self, source: Source) -> list[ft.Control]:
        metadata = source.metadata
        lines = [
            str(metadata.get("url") or source.origin_path or ""),
            str(metadata.get("accessed_at") or ""),
        ]
        if source.sha256:
            lines.append(f"sha256 {source.sha256[:16]}…")
        if metadata.get("archived") is False:
            lines.append("Contenuto non archiviato: la citazione resta l'URL.")
        text = (source.extracted_text or "").strip()
        excerpt = text[:4000] + ("…" if len(text) > 4000 else "")
        return [
            ft.Text(
                "\n".join(line for line in lines if line),
                size=11,
                color=theme.MUTED,
                selectable=True,
            ),
            ft.Text(
                excerpt or "_Nessun testo archiviato._",
                size=12,
                selectable=True,
            ),
        ]

    def _file_detail(self, source: Source) -> list[ft.Control]:
        metadata = source.metadata
        parts = [
            source.origin_path or source.stored_path or "",
            source.mime,
            f"{metadata.get('pages', 0)} pagine"
            if metadata.get("pages")
            else "",
            "serve OCR" if metadata.get("needs_ocr") else "",
        ]
        text = (source.extracted_text or "").strip()
        excerpt = text[:4000] + ("…" if len(text) > 4000 else "")
        return [
            ft.Text(
                " · ".join(part for part in parts if part),
                size=11,
                color=theme.MUTED,
                selectable=True,
            ),
            ft.Text(
                excerpt or "_Nessun testo estratto._",
                size=12,
                selectable=True,
            ),
        ]


def _subtitle(source: Source) -> str:
    metadata = source.metadata
    if source.kind == "research":
        query = str(metadata.get("query") or "").strip()
        if query:
            return query[:90]
        abstract = str(metadata.get("abstract") or "").strip()
        return abstract[:90]
    if source.kind == "web":
        url = str(metadata.get("url") or "")
        return url[:90]
    if metadata.get("pages"):
        return f"{metadata['pages']} pagine"
    return source.origin_path or ""


__all__ = ["KIND_STYLE", "SourcesPanel"]
