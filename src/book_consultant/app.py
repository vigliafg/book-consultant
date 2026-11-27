"""Avvio e composizione dell'app Flet."""

from __future__ import annotations

import contextlib
import logging

import flet as ft

from .backup import check_integrity
from .config import APP_NAME, APP_VERSION, app_paths, load_settings
from .db import open_database
from .logs import log_event, setup_logging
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
    with contextlib.suppress(OSError):
        setup_logging(paths)
    log_event(logging.INFO, "avvio", version=APP_VERSION)
    settings = load_settings(paths)

    db_status = "Database non inizializzato"
    conn = None
    try:
        paths.ensure()
        conn = open_database(paths.database)
        db_status = "Database pronto"
        ok, detail = check_integrity(conn)
        if not ok:
            log_event(
                logging.WARNING, "controllo database", result=detail
            )
            db_status = "Database con avvisi"
    except Exception as exc:  # pragma: no cover - dipende dal filesystem
        db_status = f"Database non disponibile: {type(exc).__name__}"
        log_event(
            logging.ERROR,
            "database non disponibile",
            error=type(exc).__name__,
        )

    shell = Shell(page, paths, settings, db_status, conn)
    page.on_disconnect = shell.on_disconnect
    page.on_keyboard_event = shell.on_key
    page.add(shell.build())
    shell.on_mounted()

    if settings.theme_mode == "light":
        page.theme_mode = ft.ThemeMode.LIGHT
    page.update()
