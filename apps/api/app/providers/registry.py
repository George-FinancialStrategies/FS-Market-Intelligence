from __future__ import annotations

from app.config import Settings, get_settings

from .base import MarketDataProvider, ProviderDisabled


def get_provider(settings: Settings | None = None) -> MarketDataProvider:
    """Return the configured provider. Real adapters are off unless explicitly enabled."""
    s = settings or get_settings()
    if s.provider == "fixture":
        from .fixture import FixtureProvider

        return FixtureProvider()
    if s.provider == "eodhd":
        if not s.eodhd_enabled:
            raise ProviderDisabled(
                "FS_PROVIDER=eodhd but FS_EODHD_ENABLED is not true. Confirm data rights first "
                "(docs/data-licensing/RIGHTS_MATRIX.md).")
        from .eodhd import EodhdProvider

        return EodhdProvider(s)
    raise ValueError(f"unknown provider {s.provider!r}; add it in app/providers/registry.py")
