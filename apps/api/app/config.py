"""Application settings. Secrets are never stored here or sent to the browser."""
from __future__ import annotations

import getpass
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("FS_DB_PATH", REPO_ROOT / "data" / "fsmi.db")))
    provider: str = field(default_factory=lambda: os.environ.get("FS_PROVIDER", "fixture").lower())
    eodhd_enabled: bool = field(default_factory=lambda: _flag("FS_EODHD_ENABLED", False))
    default_user: str = field(default_factory=lambda: os.environ.get("FS_DEFAULT_USER") or getpass.getuser())
    group_editors: frozenset = field(default_factory=lambda: frozenset(
        x.strip().lower() for x in os.environ.get("FS_GROUP_EDITORS", "").split(",") if x.strip()))
    scheduler_enabled: bool = field(default_factory=lambda: _flag("FS_SCHEDULER", True))
    refresh_interval_minutes: int = field(default_factory=lambda: int(os.environ.get("FS_REFRESH_INTERVAL_MIN", "15")))
    post_close_buffer_minutes: int = field(default_factory=lambda: int(os.environ.get("FS_POST_CLOSE_BUFFER_MIN", "45")))

    def __post_init__(self) -> None:
        object.__setattr__(self, "db_path", Path(self.db_path))


def get_settings() -> Settings:
    return Settings()
