from __future__ import annotations

import json

from book_consultant.config import DEFAULT_MODEL, IMAGE_MODEL
from book_consultant.env_check import as_json, collect_environment, format_table, hard_failures
from book_consultant.keys import key_source, load_api_key, mask_key


def test_collect_environment_has_core_checks():
    checks = {check.name: check for check in collect_environment()}
    assert {"python", "flet", "sqlite-fts5", "pandoc", "dot", "openrouter-key"} <= set(checks)
    assert checks["python"].status == "ok"
    assert checks["flet"].status == "ok"
    assert checks["sqlite-fts5"].status == "ok"


def test_statuses_are_valid():
    assert {check.status for check in collect_environment()} <= {"ok", "warn", "missing"}


def test_models_are_reported():
    detail = {check.name: check.detail for check in collect_environment()}
    assert detail["model-text"] == DEFAULT_MODEL
    assert detail["model-image"] == IMAGE_MODEL


def test_json_never_contains_a_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-segreta-di-prova-000000")
    payload = json.dumps(as_json(collect_environment()), ensure_ascii=False)
    assert "sk-or-v1-segreta" not in payload
    assert "000000" not in payload


def test_key_source_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test")
    assert key_source() == "env"
    assert load_api_key() == "sk-or-v1-test"


def test_key_file_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "openr.txt").write_text("sk-or-v1-da-file\n", encoding="utf-8")
    assert key_source() == "file"
    assert load_api_key() == "sk-or-v1-da-file"


def test_mask_key():
    assert mask_key(None) == "assente"
    assert mask_key("sk-or-v1-abcdefghijklmnop") == "sk-or-…mnop"


def test_hard_failures_only_critical(monkeypatch):
    checks = collect_environment()
    assert hard_failures(checks) == []


def test_format_table_contains_names():
    text = format_table(collect_environment())
    assert "python" in text
    assert "openrouter-key" in text
