"""Lettura della chiave API, senza mai esporla in log o eccezioni.

Ordine: ``OPENROUTER_API_KEY`` → ``~/openr.txt`` → keyring.
"""

from __future__ import annotations

import os
from pathlib import Path

KEYRING_SERVICE = "book-consultant"
KEYRING_USERNAME = "openrouter"
KEY_FILE = "openr.txt"


def key_file_path() -> Path:
    return Path.home() / KEY_FILE


def load_api_key() -> str | None:
    """Restituisce la chiave o ``None``. Non stampa mai il valore."""
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if env_key:
        return env_key

    path = key_file_path()
    try:
        if path.exists():
            key = path.read_text(encoding="utf-8").strip()
            if key:
                return key
    except OSError:
        pass

    try:
        import keyring

        key = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
        if key and key.strip():
            return key.strip()
    except Exception:
        return None
    return None


def key_source() -> str:
    """Origine della chiave: ``env``, ``file``, ``keyring`` o ``none``."""
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return "env"
    path = key_file_path()
    try:
        if path.exists() and path.read_text(encoding="utf-8").strip():
            return "file"
    except OSError:
        pass
    try:
        import keyring

        if keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME):
            return "keyring"
    except Exception:
        pass
    return "none"


def mask_key(key: str | None) -> str:
    if not key:
        return "assente"
    if len(key) <= 10:
        return "••••"
    return f"{key[:6]}…{key[-4:]}"
