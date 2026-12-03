"""Application settings. Secrets are never stored here or sent to the browser."""
from __future__ import annotations

import getpass
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _default_user() -> str:
    """The Windows/OS account running the server. Containers may run as a uid with no passwd entry."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "user"


def load_env_file(path: Path | None = None) -> list[str]:
    """Load KEY=VALUE lines from a .env file into os.environ WITHOUT overriding variables already set.

    Called by the server and the command-line scripts (never on import, so tests are not affected by a
    developer's .env). Supports comments, `export KEY=...` and single/double quotes. Returns the keys it set.
    """
    p = path or REPO_ROOT / ".env"
    if not p.is_file():
        return []
    loaded: list[str] = []
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"') and value.endswith(value[:1]) and len(value) >= 2:
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("FS_DB_PATH", REPO_ROOT / "data" / "fsmi.db")))
    provider: str = field(default_factory=lambda: os.environ.get("FS_PROVIDER", "fixture").lower())
    eodhd_enabled: bool = field(default_factory=lambda: _flag("FS_EODHD_ENABLED", False))
    default_user: str = field(default_factory=lambda: os.environ.get("FS_DEFAULT_USER") or _default_user())
    group_editors: frozenset = field(default_factory=lambda: frozenset(
        x.strip().lower() for x in os.environ.get("FS_GROUP_EDITORS", "").split(",") if x.strip()))
    scheduler_enabled: bool = field(default_factory=lambda: _flag("FS_SCHEDULER", True))
    refresh_interval_minutes: int = field(default_factory=lambda: int(os.environ.get("FS_REFRESH_INTERVAL_MIN", "15")))
    post_close_buffer_minutes: int = field(default_factory=lambda: int(os.environ.get("FS_POST_CLOSE_BUFFER_MIN", "45")))
    # Email alerts (optional). The password is a secret: FS_SMTP_PASSWORD / FS_SMTP_PASSWORD_FILE / Credential Manager.
    smtp_host: str = field(default_factory=lambda: os.environ.get("FS_SMTP_HOST", "").strip())
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("FS_SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.environ.get("FS_SMTP_USER", "").strip())
    smtp_from: str = field(default_factory=lambda: os.environ.get("FS_SMTP_FROM", "").strip())
    smtp_security: str = field(default_factory=lambda: os.environ.get("FS_SMTP_SECURITY", "starttls").strip().lower())   # starttls | ssl | none
    email_allowed_domains: frozenset = field(default_factory=lambda: frozenset(
        x.strip().lower().lstrip("@") for x in os.environ.get("FS_EMAIL_ALLOWED_DOMAINS", "").split(",") if x.strip()))

    def __post_init__(self) -> None:
        object.__setattr__(self, "db_path", Path(self.db_path))
        if self.smtp_security not in ("starttls", "ssl", "none"):
            raise ValueError("FS_SMTP_SECURITY must be starttls, ssl or none")


def get_settings() -> Settings:
    return Settings()
