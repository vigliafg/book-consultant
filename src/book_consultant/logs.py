"""Log applicativi su file, con rotazione e senza segreti.

Il log non è mai il posto dove cercare contenuti dell'utente: si registrano
eventi, dimensioni, tempi ed errori tipizzati. Prima di scrivere, ogni testo
passa da ``redact`` che elimina chiavi e token.
"""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import AppPaths

LOGGER_NAME = "book_consultant"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3
LOG_FILENAME = "app.log"

_REDACTIONS = (
    re.compile(r"(sk-or-v1-)[A-Za-z0-9._-]+"),
    re.compile(r"(sk-[A-Za-z0-9._-]{20,})"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE),
    re.compile(
        r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*)[^\s,;\"']+",
        re.IGNORECASE,
    ),
)


def redact(text: str) -> str:
    """Rimuove chiavi e token da un testo destinato al log."""
    if not text:
        return text
    value = str(text)
    value = _REDACTIONS[0].sub(r"\1<redacted>", value)
    value = _REDACTIONS[1].sub("<redacted>", value)
    value = _REDACTIONS[2].sub(r"\1<redacted>", value)
    value = _REDACTIONS[3].sub(r"\1<redacted>", value)
    return value


def setup_logging(
    paths: AppPaths,
    *,
    level: int = logging.INFO,
    filename: str = LOG_FILENAME,
) -> Path:
    """Configura il log su ``paths.logs`` e restituisce il percorso."""
    paths.ensure()
    target = Path(paths.logs) / filename
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            logger.removeHandler(handler)
            handler.close()
    handler = RotatingFileHandler(
        target,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    logger.addHandler(handler)
    logger.propagate = False
    return target


def get_logger(name: str = LOGGER_NAME) -> logging.Logger:
    return logging.getLogger(name)


def log_event(level: int, message: str, **fields: object) -> None:
    """Evento strutturato in forma compatta, con redazione."""
    details = " ".join(
        f"{key}={redact(str(value))}" for key, value in fields.items()
    )
    get_logger().log(level, redact(message) + (f" {details}" if details else ""))


__all__ = [
    "BACKUP_COUNT",
    "LOG_FILENAME",
    "LOGGER_NAME",
    "MAX_BYTES",
    "get_logger",
    "log_event",
    "redact",
    "setup_logging",
]
