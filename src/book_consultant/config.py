"""Percorsi, costanti e impostazioni dell'applicazione."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_NAME = "Book Consultant"
APP_SLUG = "book-consultant"
APP_VERSION = "0.1.0"

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "meta/muse-spark-1.3-contributor"
STANDARD_MODEL = "meta/muse-spark-1.3"
IMAGE_MODEL = "google/gemini-3.1-flash-lite-image"

CONTRIBUTOR_MODELS = frozenset({DEFAULT_MODEL})


@dataclass(frozen=True)
class AppPaths:
    """Tutti i percorsi runtime, derivati da una sola radice."""

    root: Path

    @property
    def database(self) -> Path:
        return self.root / "book-consultant.db"

    @property
    def brain(self) -> Path:
        return self.root / "brain.json"

    @property
    def settings(self) -> Path:
        return self.root / "settings.json"

    @property
    def assets(self) -> Path:
        return self.root / "assets"

    @property
    def sources(self) -> Path:
        return self.root / "sources"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    def ensure(self) -> None:
        for directory in (
            self.root,
            self.assets,
            self.sources,
            self.exports,
            self.logs,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def default_root() -> Path:
    override = os.environ.get("BOOK_CONSULTANT_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / APP_SLUG


def app_paths(root: Path | None = None) -> AppPaths:
    return AppPaths(root=(root or default_root()).expanduser())


@dataclass
class Settings:
    model: str = DEFAULT_MODEL
    image_model: str = IMAGE_MODEL
    theme_mode: str = "dark"
    contributor_acknowledged: bool = False
    preview_width: int = 520
    retention_max_bytes: int = 500 * 1024 * 1024
    web_enabled: bool = True
    search_provider: str = "duckduckgo"
    image_generation: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_contributor_model(self) -> bool:
        return self.model in CONTRIBUTOR_MODELS


def load_settings(paths: AppPaths) -> Settings:
    path = paths.settings
    if not path.exists():
        return Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    known = {f for f in Settings.__dataclass_fields__ if f != "extra"}
    return Settings(**{key: value for key, value in data.items() if key in known})


def save_settings(paths: AppPaths, settings: Settings) -> None:
    paths.ensure()
    path = paths.settings
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    tmp.replace(path)
