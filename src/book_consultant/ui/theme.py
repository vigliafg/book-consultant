"""Palette e tema Flet dell'applicazione."""

from __future__ import annotations

import flet as ft

BG = "#0b0f14"
PANEL = "#121821"
PANEL_ALT = "#161f2b"
BORDER = "#243044"
TEXT = "#e6edf3"
MUTED = "#8b98a9"
ACCENT = "#7aa2f7"
GREEN = "#9ece6a"
YELLOW = "#e0af68"
RED = "#f7768e"
PURPLE = "#bb9af7"


def app_theme() -> ft.Theme:
    return ft.Theme(
        use_material3=True,
        color_scheme=ft.ColorScheme(
            primary=ACCENT,
            on_primary="#0b0f14",
            secondary=GREEN,
            on_secondary="#0b0f14",
            surface=PANEL,
            on_surface=TEXT,
            surface_container=PANEL_ALT,
            on_surface_variant=MUTED,
            outline=BORDER,
            error=RED,
        ),
        scaffold_bgcolor=BG,
        divider_color=BORDER,
    )
