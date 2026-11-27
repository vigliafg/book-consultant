"""Avvio e composizione dell'app Flet."""

from __future__ import annotations

import flet as ft

from .config import APP_NAME, app_paths, load_settings
from .db import open_database
from .ui import theme
from .ui.shell import Shell


def main(page: ft.Page) -> None:
    page.title = APP_NAME
    page.padding = 0
    page.spacing = 0
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = theme.app_theme()
    page.bgcolor = theme.BG
    page.window.width = 1440
    page.window.height = 900
    page.window.min_width = 1100
    page.window.min_height = 700

    paths = app_paths()
    settings = load_settings(paths)

    db_status = "Database non inizializzato"
    conn = None
    try:
        paths.ensure()
        conn = open_database(paths.database)
        db_status = "Database pronto"
    except Exception as exc:  # pragma: no cover - dipende dal filesystem
        db_status = f"Database non disponibile: {type(exc).__name__}"

    shell = Shell(page, paths, settings, db_status, conn)
    page.on_disconnect = shell.on_disconnect
    page.on_keyboard_event = shell.on_key
    page.add(shell.build())
    shell.on_mounted()

    if settings.theme_mode == "light":
        page.theme_mode = ft.ThemeMode.LIGHT
    page.update()
