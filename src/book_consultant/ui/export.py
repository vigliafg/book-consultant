"""Dialogo di export: formato, opzioni, preflight e risultato."""

from __future__ import annotations

from pathlib import Path

import flet as ft

from ..config import AppPaths
from ..editor import EditorState
from ..exporters import (
    FORMAT_LABELS,
    ExportError,
    ExportOptions,
    Preflight,
    check_export_environment,
    default_export_path,
    export_document,
)
from ..render import render_warnings
from ..repo import ValidationError
from . import theme
from .editor import EditorView


class ExportDialog:
    def __init__(
        self,
        page: ft.Page,
        editor_view: EditorView,
        paths: AppPaths,
        *,
        preflight: Preflight | None = None,
    ) -> None:
        self.page = page
        self.editor_view = editor_view
        self.paths = paths
        self.preflight = preflight or check_export_environment()
        self.format = (
            "docx" if self.preflight.available("docx") else "md"
        )
        self.destination = self._default_destination()
        self._build_controls()

    @property
    def state(self) -> EditorState | None:
        return self.editor_view.state

    def _default_destination(self) -> Path:
        state = self.state
        name = (
            state.project.name
            if state is not None and state.project is not None
            else "documento"
        )
        return default_export_path(self.paths, name, self.format)

    def _build_controls(self) -> None:
        available = [
            fmt for fmt in FORMAT_LABELS if self.preflight.available(fmt)
        ]
        self._format = ft.Dropdown(
            label="Formato",
            value=self.format,
            options=[
                ft.dropdown.Option(key=fmt, text=FORMAT_LABELS[fmt])
                for fmt in available
            ],
            on_select=self._on_format,
            dense=True,
            text_size=12,
        )
        self._toc = ft.Switch(label="Indice", value=True)
        self._frontmatter = ft.Switch(label="Frontmatter", value=True)
        self._destination = ft.TextField(
            label="File",
            value=str(self.destination),
            text_size=11,
            dense=True,
        )
        messages: list[ft.Control] = []
        if self.preflight.messages:
            for message in self.preflight.messages:
                messages.append(
                    ft.Text(message, size=10, color=theme.YELLOW)
                )
        state = self.state
        if state is not None and state.is_open:
            for warning in render_warnings(state):
                messages.append(
                    ft.Text(warning, size=10, color=theme.YELLOW)
                )
        self._messages = ft.Column(spacing=4, controls=messages)
        self._status = ft.Text("", size=11, color=theme.MUTED, selectable=True)
        self._export_button = ft.Button(
            "Esporta",
            icon=ft.Icons.FILE_DOWNLOAD,
            on_click=lambda _: self.export(),
        )
        self.dialog = ft.AlertDialog(
            title=ft.Text("Esporta documento"),
            content=ft.Column(
                spacing=10,
                tight=True,
                scroll=ft.ScrollMode.AUTO,
                width=560,
                controls=[
                    self._format,
                    ft.Row(
                        spacing=16,
                        controls=[self._toc, self._frontmatter],
                    ),
                    self._destination,
                    self._messages,
                    self._status,
                ],
            ),
            actions=[
                ft.TextButton(
                    "Annulla",
                    on_click=lambda _: self.page.pop_dialog(),
                ),
                self._export_button,
            ],
        )

    def show(self) -> None:
        self.page.show_dialog(self.dialog)

    def _on_format(self, event: ft.Event[ft.Dropdown]) -> None:
        selected = event.control.value or "md"
        if selected != self.format:
            self.format = selected
            self.destination = default_export_path(
                self.paths,
                self.state.project.name
                if self.state is not None and self.state.project is not None
                else "documento",
                selected,
            )
            self._destination.value = str(self.destination)
        self.page.update()

    def export(self) -> None:
        state = self.state
        if state is None or not state.is_open:
            self._fail("Apri o crea un progetto prima di esportare.")
            return
        destination_text = (self._destination.value or "").strip()
        destination = (
            Path(destination_text).expanduser()
            if destination_text
            else self._default_destination()
        )
        options = ExportOptions(
            format=self.format,
            include_toc=bool(self._toc.value),
            include_frontmatter=bool(self._frontmatter.value),
        )
        try:
            result = export_document(
                state,
                self.paths,
                destination,
                options,
                preflight=self.preflight,
            )
        except (ExportError, ValidationError) as exc:
            self._fail(str(exc) or "Export non riuscito.")
            return
        except Exception as exc:  # pragma: no cover - difensivo
            self._fail(f"Errore imprevisto durante l'export ({type(exc).__name__}).")
            return
        self._destination.value = str(result.path)
        self._status.value = (
            f"Esportato in {result.path} · {_size(result.bytes_written)}"
        )
        self._status.color = theme.GREEN
        if result.warnings:
            self._messages.controls.extend(
                ft.Text(text, size=10, color=theme.YELLOW)
                for text in result.warnings
            )
        self.editor_view.refresh()
        self.page.update()

    def _fail(self, message: str) -> None:
        self._status.value = message
        self._status.color = theme.RED
        self.page.update(self._status)


def _size(value: int) -> str:
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value / (1024 * 1024):.1f} MB"


__all__ = ["ExportDialog"]
