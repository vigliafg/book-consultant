"""Spike Flet: rendering di 20 sezioni × 50 blocchi e latenza di interazione.

Modalità:
- `realistic` (default): una sola sezione espansa (50 blocchi), 19 collassate.
- `worst`: tutte le 20 sezioni espanse (1000 blocchi).

Misure:
- tempo di costruzione dell'albero e primo `page.update()`;
- tempo di patch di un blocco attivo (50 aggiornamenti);
- round-trip `focus()` verso il client;
- intervalli tra eventi `on_change` mentre `xdotool` digita (se disponibile);
- espansione di una sezione collassata (modalità realistic).

Uso:
    PROBE_MODE=realistic flet run spikes/editor_probe.py
    python spikes/run_editor_probe.sh
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
from pathlib import Path

import flet as ft

T0 = time.perf_counter()
MODE = os.environ.get("PROBE_MODE", "realistic")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_result_env = os.environ.get("PROBE_RESULT", f"spikes/results/editor_{MODE}.json")
RESULT_PATH = Path(_result_env)
if not RESULT_PATH.is_absolute():
    RESULT_PATH = PROJECT_ROOT / RESULT_PATH
TYPING_WAIT_S = float(os.environ.get("PROBE_TYPING_WAIT", "2"))
SECTIONS = 20
BLOCKS_PER_SECTION = 50

typing_events: list[float] = []


def record_change(e: ft.Event[ft.TextField]) -> None:
    typing_events.append(time.perf_counter())


def make_block(section_index: int, block_index: int) -> ft.TextField:
    return ft.TextField(
        value=(
            f"Sezione {section_index + 1}, blocco {block_index + 1}. "
            "Testo di prova per misurare il costo di rendering e di digitazione. "
            "Seconda riga di contenuto sintetico."
        ),
        multiline=True,
        min_lines=2,
        max_lines=8,
        text_size=14,
        border=ft.NoInputBorder(),
        content_padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        on_change=record_change,
    )


def make_section(section_index: int, expanded: bool) -> ft.Control:
    blocks = (
        [make_block(section_index, i) for i in range(BLOCKS_PER_SECTION)]
        if expanded
        else []
    )
    return ft.Container(
        border=ft.Border.all(1, ft.Colors.with_opacity(0.18, ft.Colors.WHITE)),
        border_radius=10,
        padding=8,
        content=ft.Column(
            spacing=4,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.KEYBOARD_ARROW_DOWN
                            if expanded
                            else ft.Icons.KEYBOARD_ARROW_RIGHT,
                            size=18,
                        ),
                        ft.Text(
                            f"Capitolo {section_index + 1}",
                            weight=ft.FontWeight.W_600,
                            size=15,
                        ),
                        ft.Text(
                            f"{BLOCKS_PER_SECTION} blocchi",
                            size=12,
                            color=ft.Colors.GREY,
                        ),
                    ]
                ),
                *blocks,
            ],
        ),
    )


def build_sections() -> list[ft.Control]:
    return [
        make_section(i, expanded=(MODE == "worst" or i == 0))
        for i in range(SECTIONS)
    ]


def main(page: ft.Page) -> None:
    t_main = time.perf_counter()
    page.title = "Book Consultant · spike editor"
    page.theme_mode = ft.ThemeMode.DARK
    page.window.width = 1400
    page.window.height = 900

    active = make_block(0, 0)
    active.autofocus = True

    def on_change(e: ft.Event[ft.TextField]) -> None:
        record_change(e)

    active.on_change = on_change

    header = ft.Row(
        controls=[
            ft.Text("Spike editor", size=20, weight=ft.FontWeight.BOLD),
            ft.Text(
                f"modalità {MODE}: {SECTIONS} sezioni × {BLOCKS_PER_SECTION} blocchi",
                size=12,
                color=ft.Colors.GREY,
            ),
        ]
    )

    t_build = time.perf_counter()
    sections = build_sections()
    sections_column = ft.Column(controls=sections, spacing=8)
    root = ft.Column(
        controls=[header, active, sections_column],
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )
    page.add(root)
    t_built = time.perf_counter()
    page.update()
    t_first_update = time.perf_counter()

    timings = {
        "mode": MODE,
        "sections": SECTIONS,
        "blocks_per_section": BLOCKS_PER_SECTION,
        "expanded_sections": SECTIONS if MODE == "worst" else 1,
        "total_textfields": (
            SECTIONS * BLOCKS_PER_SECTION + 1
            if MODE == "worst"
            else BLOCKS_PER_SECTION + 1
        ),
        "import_to_main_ms": round((t_main - T0) * 1000, 1),
        "main_to_first_update_ms": round((t_first_update - t_main) * 1000, 1),
        "build_ms": round((t_built - t_build) * 1000, 1),
        "first_update_after_build_ms": round((t_first_update - t_built) * 1000, 1),
        "python_first_paint_proxy_ms": round((t_first_update - T0) * 1000, 1),
    }

    async def measure() -> None:
        await asyncio.sleep(1.5)  # lascia dipingere il primo frame
        timings["client_ready_after_ms"] = round((time.perf_counter() - T0) * 1000, 1)

        patch_times: list[float] = []
        for _ in range(50):
            start = time.perf_counter()
            active.value = active.value + "a"
            page.update(active)
            patch_times.append((time.perf_counter() - start) * 1000)
        timings["patch_update_ms_median"] = round(statistics.median(patch_times), 2)
        timings["patch_update_ms_max"] = round(max(patch_times), 2)

        round_trips: list[float] = []
        for _ in range(5):
            start = time.perf_counter()
            try:
                await active.focus()
            except Exception:
                break
            round_trips.append((time.perf_counter() - start) * 1000)
        timings["focus_roundtrip_ms_median"] = (
            round(statistics.median(round_trips), 2) if round_trips else None
        )

        if MODE == "realistic":
            start = time.perf_counter()
            sections_column.controls.insert(1, make_section(1, expanded=True))
            page.update(sections_column)
            timings["expand_section_ms"] = round((time.perf_counter() - start) * 1000, 1)

        await asyncio.sleep(TYPING_WAIT_S)

        if len(typing_events) >= 5:
            gaps = [
                (b - a) * 1000 for a, b in zip(typing_events, typing_events[1:])
            ]
            timings["typing_events"] = len(typing_events)
            timings["typing_gap_ms_median"] = round(statistics.median(gaps), 1)
            timings["typing_gap_ms_p95"] = round(
                sorted(gaps)[max(0, int(len(gaps) * 0.95) - 1)], 1
            )
            timings["typing_latency_estimate_ms"] = round(
                max(0.0, statistics.median(gaps) - 20.0), 1
            )
        else:
            timings["typing_events"] = len(typing_events)
            timings["typing_latency_estimate_ms"] = None
            timings["typing_note"] = "xdotool non ha digitato o la finestra non aveva il focus"

        timings["thresholds"] = {
            "first_paint_lt_300ms": timings["main_to_first_update_ms"] < 300,
            "patch_lt_100ms": timings["patch_update_ms_median"] < 100,
            "roundtrip_lt_100ms": (
                timings["focus_roundtrip_ms_median"] is not None
                and timings["focus_roundtrip_ms_median"] < 100
            ),
            "typing_lt_100ms": (
                timings["typing_latency_estimate_ms"] < 100
                if timings["typing_latency_estimate_ms"] is not None
                else None
            ),
        }

        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(
            json.dumps(timings, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            await page.window.close()
        except Exception:
            os._exit(0)

    page.run_task(measure)


if __name__ == "__main__":
    ft.run(main)
