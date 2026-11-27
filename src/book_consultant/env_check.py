"""Ispezione dell'ambiente: cosa c'è, cosa manca, senza esporre segreti."""

from __future__ import annotations

import platform
import shutil
import sqlite3
import stat
import sys
from dataclasses import asdict, dataclass

from .config import DEFAULT_MODEL, IMAGE_MODEL
from .keys import key_file_path, key_source


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # ok | warn | missing
    detail: str


def _binary(name: str, *, required: bool = False) -> Check:
    path = shutil.which(name)
    if path:
        return Check(name, "ok", path)
    return Check(name, "missing" if required else "warn", "non trovato")


def _python() -> Check:
    version = ".".join(str(part) for part in sys.version_info[:3])
    return Check("python", "ok", f"{version} ({platform.platform()})")


def _flet() -> Check:
    try:
        import flet

        return Check("flet", "ok", flet.__version__)
    except Exception:
        return Check("flet", "missing", "non installato")


def _sqlite() -> Check:
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE fts_probe USING fts5(text)")
        conn.close()
    except sqlite3.Error as exc:
        return Check("sqlite-fts5", "missing", f"FTS5 non disponibile: {exc}")
    return Check("sqlite-fts5", "ok", sqlite3.sqlite_version)


def _key() -> Check:
    source = key_source()
    if source == "none":
        return Check(
            "openrouter-key",
            "warn",
            "assente: impostare OPENROUTER_API_KEY, ~/openr.txt o keyring",
        )
    detail = f"origine: {source}"
    path = key_file_path()
    if source == "file" and path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            detail += f"; permessi {oct(mode)[2:]} troppo aperti (atteso 600)"
            return Check("openrouter-key", "warn", detail)
        detail += f"; permessi {oct(mode)[2:]}"
    return Check("openrouter-key", "ok", detail)


def collect_environment() -> list[Check]:
    checks = [
        _python(),
        _flet(),
        _sqlite(),
        _binary("pandoc"),
        _binary("pdflatex"),
        _binary("lualatex"),
        _binary("node"),
        _binary("npm"),
        _binary("google-chrome"),
        _binary("dot"),
        _binary("mmdc"),
        _binary("pyinstaller"),
        _key(),
    ]
    checks.append(Check("model-text", "ok", DEFAULT_MODEL))
    checks.append(Check("model-image", "ok", IMAGE_MODEL))
    return checks


def as_json(checks: list[Check]) -> list[dict[str, str]]:
    return [asdict(check) for check in checks]


def format_table(checks: list[Check]) -> str:
    icon = {"ok": "✓", "warn": "!", "missing": "✗"}
    width = max(len(check.name) for check in checks) + 1
    return "\n".join(
        f"{icon.get(check.status, '?')} {check.name.ljust(width)} {check.detail}"
        for check in checks
    )


def hard_failures(checks: list[Check]) -> list[Check]:
    """Solo ciò che impedisce l'avvio: Python, Flet, SQLite/FTS5."""
    critical = {"python", "flet", "sqlite-fts5"}
    return [check for check in checks if check.name in critical and check.status != "ok"]
