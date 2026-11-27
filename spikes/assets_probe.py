"""Spike Flet: Markdown con immagine da assets_dir, dialog scrollabile,
selezione dentro un TextField.

Uso:
    flet run spikes/assets_probe.py

Poi premere «Apri dialog» e selezionare testo nel campo in basso.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import flet as ft

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULT_PATH = PROJECT_ROOT / "spikes/results/assets_probe.json"
state = {"selection_fired": False, "dialog_opened": False}

MARKDOWN = """# Anteprima Markdown

Testo con **grassetto**, *corsivo*, `codice` e un [link](https://flet.dev).

![Figura di prova](figura.png)

| Colonna | Valore |
|---|---|
| Immagine | da assets_dir |
| Dialog | scrollabile |
| Selezione | TextField |

```mermaid
flowchart LR
    A[Import] --> B[Struttura]
```
"""


def main(page: ft.Page) -> None:
    page.title = "Book Consultant · spike asset e dialog"
    page.theme_mode = ft.ThemeMode.DARK
    page.window.width = 1200
    page.window.height = 850

    selection_label = ft.Text("Selezione: —", size=12, color=ft.Colors.GREY)

    def on_selection(e: ft.TextSelectionChangeEvent) -> None:
        text = e.selected_text
        state["selection_fired"] = True
        selection_label.value = f"Selezione ({len(text)} caratteri): {text[:80]!r}"

    text_field = ft.TextField(
        value=(
            "Seleziona una parte di questo testo con il mouse. "
            "La selezione viene letta da on_selection_change."
        ),
        multiline=True,
        min_lines=3,
        on_selection_change=on_selection,
    )

    def open_dialog(e: ft.Event[ft.Control]) -> None:
        state["dialog_opened"] = True
        page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Dialog scrollabile"),
                content=ft.Container(
                    width=600,
                    height=400,
                    content=ft.Column(
                        scroll=ft.ScrollMode.AUTO,
                        controls=[
                            ft.Text(f"Riga {i}: contenuto del dialog") for i in range(200)
                        ],
                    ),
                ),
                actions=[ft.TextButton("Chiudi", on_click=lambda _: page.pop_dialog())],
            )
        )

    page.add(
        ft.Column(
            expand=True,
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Text("Spike asset, dialog e selezione", size=20, weight=ft.FontWeight.BOLD),
                ft.Markdown(
                    MARKDOWN,
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                ),
                ft.Button("Apri dialog", on_click=open_dialog),
                selection_label,
                text_field,
            ],
        )
    )

    async def probe() -> None:
        await asyncio.sleep(1.5)
        text_field.selection = ft.TextSelection(base_offset=0, extent_offset=12)
        page.update(text_field)
        await asyncio.sleep(0.5)
        if os.environ.get("PROBE_DIALOG") == "1":
            open_dialog(None)
        await asyncio.sleep(1.0)
        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")

    page.run_task(probe)


if __name__ == "__main__":
    ft.run(main)
