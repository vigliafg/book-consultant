from __future__ import annotations

from pathlib import Path

from book_consultant.config import (
    DEFAULT_MODEL,
    STANDARD_MODEL,
    Settings,
    app_paths,
    load_settings,
    save_settings,
)


def test_paths_are_derived_from_root(tmp_path):
    paths = app_paths(tmp_path)
    assert paths.database == tmp_path / "book-consultant.db"
    assert paths.brain == tmp_path / "brain.json"
    assert paths.assets == tmp_path / "assets"
    assert paths.exports == tmp_path / "exports"


def test_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("BOOK_CONSULTANT_HOME", str(tmp_path / "custom"))
    assert app_paths().root == tmp_path / "custom"


def test_ensure_creates_directories(tmp_path):
    paths = app_paths(tmp_path / "data")
    paths.ensure()
    assert paths.assets.is_dir()
    assert paths.exports.is_dir()
    assert paths.logs.is_dir()


def test_settings_roundtrip(tmp_path):
    paths = app_paths(tmp_path)
    settings = Settings(model=STANDARD_MODEL, theme_mode="light")
    save_settings(paths, settings)
    loaded = load_settings(paths)
    assert loaded.model == STANDARD_MODEL
    assert loaded.theme_mode == "light"


def test_missing_settings_returns_defaults(tmp_path):
    loaded = load_settings(app_paths(tmp_path))
    assert loaded.model == DEFAULT_MODEL
    assert loaded.theme_mode == "dark"
    assert loaded.retention_max_bytes == 500 * 1024 * 1024


def test_broken_settings_returns_defaults(tmp_path):
    paths = app_paths(tmp_path)
    paths.settings.write_text("{non json", encoding="utf-8")
    assert load_settings(paths).model == DEFAULT_MODEL


def test_contributor_flag():
    assert Settings(model=DEFAULT_MODEL).is_contributor_model
    assert not Settings(model=STANDARD_MODEL).is_contributor_model


def test_save_is_atomic(tmp_path):
    paths = app_paths(tmp_path)
    save_settings(paths, Settings())
    assert paths.settings.exists()
    assert not list(Path(tmp_path).glob("*.tmp"))
