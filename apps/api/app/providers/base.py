from __future__ import annotations

from datetime import date, datetime
from typing import Protocol, runtime_checkable

from .models import (
    Bar,
    BarInterval,
    BarSeries,
    CorporateAction,
    FxRate,
    ProviderCapabilities,
    ProviderInstrument,
    ProviderMapping,
    Quote,
)


class ProviderError(Exception):
    """Base class for provider failures."""


class AuthError(ProviderError):
    """401/403: bad key or not entitled. Never retried."""


class RateLimited(ProviderError):
    """429 / daily quota. `retry_after` seconds if the provider said so."""

    def __init__(self, message: str = "rate limited", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class TransientError(ProviderError):
    """5xx / network. Safe to retry with backoff."""


class NotFound(ProviderError):
    """Symbol unknown to the provider."""


class ProviderDisabled(ProviderError):
    """Adapter is switched off by configuration."""


@runtime_checkable
class MarketDataProvider(Protocol):
    name: str

    async def search(self, query: str) -> list[ProviderInstrument]: ...
    async def resolve(self, mapping: ProviderMapping) -> ProviderInstrument: ...
    async def get_quote(self, instrument: ProviderInstrument) -> Quote: ...
    async def get_bars(self, instrument: ProviderInstrument, interval: BarInterval,
                       start: datetime | date, end: datetime | date) -> BarSeries: ...
    async def get_corporate_actions(self, instrument: ProviderInstrument, start: date,
                                    end: date) -> list[CorporateAction]: ...
    async def get_fx(self, base: str, quote: str, start: date, end: date) -> list[FxRate]: ...
    def capabilities(self) -> ProviderCapabilities: ...


__all__ = [
    "AuthError",
    "Bar",
    "MarketDataProvider",
    "NotFound",
    "ProviderDisabled",
    "ProviderError",
    "RateLimited",
    "TransientError",
]
