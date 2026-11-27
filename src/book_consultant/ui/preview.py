"""Anteprima del documento renderizzato in Markdown, con popup a schermo."""

from __future__ import annotations

import flet as ft

from ..config import AppPaths
from ..editor import EditorState
from ..render import RenderOptions, render_document
from . import theme
from .editor import EditorView


class PreviewPanel:
    def __init__(
        self,
        page: ft.Page,
        editor_view: EditorView,
        paths: AppPaths,
    ) -> None:
        self.page = page
        self.editor_view = editor_view
        self.paths = paths
        self.markdown = ft.Markdown(
            "",
            selectable=True,
            extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
        )
        self.status = ft.Text("", size=11, color=theme.MUTED)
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
                                ft.Icons.VISIBILITY,
                                size=18,
                                color=theme.ACCENT,
                            ),
                            ft.Text(
                                "Anteprima",
                                size=15,
                                weight=ft.FontWeight.W_600,
                            ),
                            self.status,
                            ft.Container(expand=True),
                            ft.IconButton(
                                icon=ft.Icons.REFRESH,
                                icon_size=18,
                                tooltip="Aggiorna anteprima",
                                on_click=lambda _: self.refresh(),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.FULLSCREEN,
                                icon_size=18,
                                tooltip="Apri a schermo intero",
                                on_click=lambda _: self.show_fullscreen(),
                            ),
                        ]
                    ),
                    ft.Container(height=1, bgcolor=theme.BORDER),
                    ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        controls=[self.markdown],
                    ),
                ],
            ),
        )

    def build(self) -> ft.Control:
        self.refresh(update=False)
        return self.panel

    def refresh(self, *, update: bool = True) -> None:
        state = self.state
        if state is None or not state.is_open or state.document is None:
            self.markdown.value = (
                "# Anteprima\n\nApri o crea un progetto per vedere il "
                "documento renderizzato."
            )
            self.status.value = ""
        else:
            try:
                text = render_document(
                    state,
                    RenderOptions(
                        include_frontmatter=False,
                        include_toc=True,
                        asset_prefix=str(self.paths.assets),
                    ),
                )
            except Exception as exc:  # pragma: no cover - difensivo
                text = f"# Anteprima non disponibile\n\n{type(exc).__name__}"
            self.markdown.value = text or "_Documento vuoto._"
            blocks = state.repos.blocks.list_for_document(state.document.id)
            words = sum(len(block.text.split()) for block in blocks)
            sections = state.repos.sections.count_for_document(state.document.id)
            self.status.value = f"{sections} sezioni · {words} parole"
        if update:
            self.page.update()

    def show_fullscreen(self) -> None:
        self.refresh(update=False)
        content = ft.Container(
            width=900,
            height=680,
            content=ft.Column(
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.Markdown(
                        self.markdown.value,
                        selectable=True,
                        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    )
                ],
            ),
        )
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Anteprima a schermo intero"),
                content=content,
                actions=[
                    ft.TextButton(
                        "Chiudi",
                        on_click=lambda _: self.page.pop_dialog(),
                    )
                ],
            )
        )


__all__ = ["PreviewPanel"]
