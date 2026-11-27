from __future__ import annotations

import logging
import logging.handlers

from book_consultant.config import app_paths
from book_consultant.logs import (
    LOGGER_NAME,
    get_logger,
    log_event,
    redact,
    setup_logging,
)


def test_redact_removes_keys_and_tokens():
    text = (
        "Authorization: Bearer sk-or-v1-abcdef1234567890 "
        "api_key=super-segreto token: altro password=1234"
    )

    cleaned = redact(text)

    assert "sk-or-v1-abcdef1234567890" not in cleaned
    assert "super-segreto" not in cleaned
    assert "altro" not in cleaned
    assert "1234" not in cleaned
    assert "<redacted>" in cleaned
    assert redact("messaggio normale") == "messaggio normale"
    assert redact("") == ""


def test_setup_logging_writes_redacted_events(tmp_path):
    paths = app_paths(tmp_path / "home")
    target = setup_logging(paths, level=logging.INFO)

    log_event(
        logging.INFO,
        "errore di prova",
        api_key="sk-or-v1-segreto123456789",
        detail="Bearer abcdef123456",
    )
    for handler in get_logger().handlers:
        handler.flush()

    content = target.read_text(encoding="utf-8")
    assert "errore di prova" in content
    assert "sk-or-v1-segreto123456789" not in content
    assert "abcdef123456" not in content
    assert "<redacted>" in content
    assert LOGGER_NAME in content


def test_setup_logging_is_idempotent(tmp_path):
    paths = app_paths(tmp_path / "home")
    setup_logging(paths)
    setup_logging(paths)

    handlers = [
        handler
        for handler in get_logger().handlers
        if isinstance(handler, logging.handlers.RotatingFileHandler)
    ]
    assert len(handlers) == 1
    assert handlers[0].maxBytes == 1_000_000
    assert handlers[0].backupCount == 3
