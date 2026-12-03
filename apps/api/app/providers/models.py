"""Provider-neutral data contracts. Every price-bearing response carries provenance."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum


class BarInterval(StrEnum):
    D1 = "1d"
    W1 = "1w"
    M1 = "1mo"


class LicenceClass(StrEnum):
    FIXTURE = "fixture"            # generated/recorded sample data, no market-data rights involved
    PERSONAL = "personal"          # self-serve tier, personal use only
    COMMERCIAL = "commercial"      # written commercial/internal rights confirmed
    UNCONFIRMED = "unconfirmed"    # rights not yet confirmed (default for real providers)


class Flag:
    """Quality flags attached to observations."""
    STALE = "stale"
    GAP = "gap"
    NO_ADJUSTED_CLOSE = "no_adjusted_close"
    ZERO_VOLUME = "zero_volume"
    OHLC_INCONSISTENT = "ohlc_inconsistent"
    DELAYED = "delayed"
    NON_EXCHANGE_PRICE = "non_exchange_price"   # aggregated/OTC sourced; may differ from exchange close
    DERIVED = "derived"                          # computed locally (e.g. weekly from daily)
    FIXTURE = "fixture_data"


@dataclass(frozen=True)
class Provenance:
    source: str
    retrieved_at: datetime
    source_timestamp: datetime | None
    licence_class: LicenceClass
    is_adjusted: bool
    is_delayed: bool
    quality_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderMapping:
    """FS investment -> provider symbol. Key = instrument + share class + venue + currency."""
    provider: str
    provider_symbol: str                 # e.g. FPH.NZ
    venue_mic: str | None = None
    currency: str | None = None
    isin: str | None = None
    share_class: str | None = None
    type: str = "SHARE"


@dataclass(frozen=True)
class ProviderInstrument:
    provider: str
    symbol: str
    name: str = ""
    type: str = "SHARE"
    venue_mic: str | None = None
    currency: str | None = None
    isin: str | None = None
    country: str | None = None


@dataclass(frozen=True)
class Bar:
    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    adjusted_close: float | None
    volume: float | None
    quality_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class BarSeries:
    """Result of get_bars: bars plus response-level provenance."""
    instrument: ProviderInstrument
    interval: BarInterval
    bars: list[Bar]
    provenance: Provenance
    currency: str | None = None


@dataclass(frozen=True)
class Quote:
    instrument: ProviderInstrument
    price: float
    currency: str | None
    provenance: Provenance
    previous_close: float | None = None


@dataclass(frozen=True)
class CorporateAction:
    action_type: str                  # DIVIDEND | SPLIT
    ex_date: date
    amount: float | None = None       # dividend per share (as paid / unadjusted)
    ratio: float | None = None        # split: new shares per old share (2.0 = 2-for-1)
    currency: str | None = None
    provenance: Provenance | None = None


@dataclass(frozen=True)
class FxRate:
    base: str
    quote: str
    date: date
    rate: float                       # units of quote per 1 base
    provenance: Provenance


@dataclass(frozen=True)
class ProviderCapabilities:
    name: str
    intervals: tuple[BarInterval, ...] = (BarInterval.D1, BarInterval.W1, BarInterval.M1)
    has_adjusted_close: bool = True
    has_corporate_actions: bool = True
    has_fx: bool = True
    has_search: bool = True
    has_quotes: bool = True
    supports_managed_funds: bool = False
    licence_class: LicenceClass = LicenceClass.UNCONFIRMED
    is_delayed: bool = True
    notes: tuple[str, ...] = field(default_factory=tuple)
