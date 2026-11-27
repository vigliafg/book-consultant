"""Avvio dell'app quando lanciata con ``flet run src/main.py``."""

from __future__ import annotations

import flet as ft

from book_consultant.app import main


def run() -> None:
    ft.run(main)


if __name__ == "__main__":
    run()
