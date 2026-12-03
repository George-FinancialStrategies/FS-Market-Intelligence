"""EODHD adapter. OFF by default: enable with FS_EODHD_ENABLED=true and an API key.

Response shapes follow the current official docs (https://eodhd.com/financial-apis/, read 2026-12-02):
  GET /api/eod/{SYMBOL}      -> [{date, open, high, low, close, adjusted_close, volume}]
  GET /api/div/{SYMBOL}      -> [{date, declarationDate, recordDate, paymentDate, period, value,
                                  unadjustedValue, currency}]
  GET /api/splits/{SYMBOL}   -> [{date, split: "4.000000/1.000000"}]   (new/old, a string)
  GET /api/search/{query}    -> [{Code, Exchange, Name, Type, Country, Currency, ISIN, ...}]
  GET /api/real-time/{SYMBOL}-> {code, timestamp (unix s), gmtoffset, close, previousClose, ...}
Errors: 401 bad key, 403 not entitled, 402 daily quota, 429 per-minute limit (Retry-After), 404 unknown.

NOT confirmed from the docs (verify with the exchange list before relying on them):
  * the exchange code for NZX ("NZ"), ASX ("AU") and Euronext Amsterdam ("AS");
  * NZDUSD.FOREX style FX symbols and the FX response shape.
Both are therefore config-driven (see EXCHANGE_CODES) and surfaced by scripts/check_coverage.py.

Licensing: the self-serve tiers are described by the vendor as personal use. Rights for Financial
Strategies are unconfirmed (docs/data-licensing/RIGHTS_MATRIX.md), so responses default to
licence_class="unconfirmed" unless FS_EODHD_LICENCE_CLASS says otherwise.
"""
from __future__ import annotations

import os
from datetime import UTC, date, datetime
from urllib.parse import quote as urlquote

import httpx

from app.analytics.resample import resample
from app.config import Settings, get_settings
from app.secrets import get_secret

from .base import AuthError, NotFound, ProviderDisabled, RateLimited, TransientError
from .models import (
    Bar,
    BarInterval,
    BarSeries,
    CorporateAction,
    Flag,
    FxRate,
    LicenceClass,
    Provenance,
    ProviderCapabilities,
    ProviderInstrument,
    ProviderMapping,
    Quote,
)

NAME = "eodhd"
BASE_URL = "https://eodhd.com/api"

# MIC -> EODHD exchange code. "US" is confirmed in the docs; the rest are UNVERIFIED defaults.
# LIVE CHECK, 3 Dec 2026: ASX (AU), US and Amsterdam (AS) and FOREX symbols were confirmed against the real API.
# NZX is NOT confirmed: "NZ" returned "no data" for FPH.NZ, and EODHD's own exchange list (70 exchanges) has no New Zealand
# entry at all. Do not rely on EODHD for NZX until the vendor confirms coverage in writing (VENDOR_QUESTIONS.md, Q13).
EXCHANGE_CODES: dict[str, str] = {
    "XNZE": "NZ", "XASX": "AU", "XNAS": "US", "XNYS": "US", "ARCX": "US", "XAMS": "AS",
}
_REVERSE = {"NZ": "XNZE", "AU": "XASX", "US": "XNYS", "AS": "XAMS"}
_TYPES = {"common stock": "SHARE", "etf": "ETF", "fund": "FUND", "index": "INDEX", "stock": "SHARE"}


def eodhd_symbol(code: str, mic: str | None) -> str:
    """Build SYMBOL.EXCHANGE from a bare code and a MIC (FX handled by the caller)."""
    if "." in code:
        return code
    return f"{code}.{EXCHANGE_CODES[mic]}" if mic in EXCHANGE_CODES else code


def _f(v) -> float | None:
    return None if v is None or v == "NA" else float(v)


def parse_split(text: str) -> float:
    num, den = text.split("/")
    return float(num) / float(den)


class EodhdProvider:
    name = NAME

    def __init__(self, settings: Settings | None = None, *, api_key: str | None = None,
                 client: httpx.AsyncClient | None = None, now: datetime | None = None,
                 enabled: bool | None = None, licence_class: LicenceClass | None = None):
        s = settings or get_settings()
        self._enabled = s.eodhd_enabled if enabled is None else enabled
        self._key = api_key
        self._client = client
        self._now = now
        lc = licence_class or LicenceClass(os.environ.get("FS_EODHD_LICENCE_CLASS", "unconfirmed"))
        self._licence = lc

    # -------------------------------------------------------------- http
    def _token(self) -> str:
        if not self._enabled:
            raise ProviderDisabled("EODHD adapter is disabled (set FS_EODHD_ENABLED=true).")
        key = self._key or get_secret("EODHD_API_KEY")
        if not key:
            raise AuthError("No EODHD API key (env FS_EODHD_API_KEY or Windows Credential Manager).")
        return key

    async def _get(self, path: str, params: dict | None = None):
        token = self._token()
        q = {"api_token": token, "fmt": "json", **(params or {})}
        client = self._client or httpx.AsyncClient(timeout=30)
        try:
            resp = await client.get(f"{BASE_URL}{path}", params=q)
        except httpx.HTTPError as exc:  # never echo the URL: it contains the token
            raise TransientError(f"network error talking to EODHD: {type(exc).__name__}") from None
        finally:
            if self._client is None:
                await client.aclose()
        sc = resp.status_code
        if sc in (401, 403):
            raise AuthError(f"EODHD refused the request ({sc}): bad key or not entitled.")
        if sc == 402:
            raise RateLimited("EODHD daily API quota exhausted", retry_after=None)
        if sc == 429:
            ra = resp.headers.get("Retry-After")
            raise RateLimited("EODHD per-minute limit", float(ra) if ra and ra.isdigit() else None)
        if sc == 404:
            raise NotFound(f"EODHD has no data for {path}")
        if sc >= 500:
            raise TransientError(f"EODHD server error {sc}")
        if sc >= 400:
            raise TransientError(f"EODHD unexpected status {sc}")
        try:
            return resp.json()
        except ValueError:
            raise TransientError("EODHD returned a non-JSON body") from None

    def _utcnow(self) -> datetime:
        return self._now or datetime.now(UTC)

    def _prov(self, *, adjusted: bool, delayed: bool = True, flags: tuple[str, ...] = (),
              src_ts: datetime | None = None) -> Provenance:
        return Provenance(NAME, self._utcnow(), src_ts, self._licence, adjusted, delayed, flags)

    # -------------------------------------------------------------- interface
    async def search(self, query: str) -> list[ProviderInstrument]:
        rows = await self._get(f"/search/{urlquote(query, safe='')}", {"limit": 15})
        out = []
        for r in rows:
            code, ex = r.get("Code", ""), r.get("Exchange", "")
            out.append(ProviderInstrument(
                provider=NAME, symbol=f"{code}.{ex}", name=r.get("Name", ""),
                type=_TYPES.get(str(r.get("Type", "")).lower(), "SHARE"),
                venue_mic=_REVERSE.get(ex), currency=r.get("Currency"), isin=r.get("ISIN") or None,
                country=r.get("Country")))
        return out

    async def resolve(self, mapping: ProviderMapping) -> ProviderInstrument:
        return ProviderInstrument(NAME, mapping.provider_symbol, type=mapping.type,
                                  venue_mic=mapping.venue_mic, currency=mapping.currency,
                                  isin=mapping.isin)

    async def get_bars(self, instrument: ProviderInstrument, interval: BarInterval,
                       start: datetime | date, end: datetime | date) -> BarSeries:
        lo = start.date() if isinstance(start, datetime) else start
        hi = end.date() if isinstance(end, datetime) else end
        rows = await self._get(f"/eod/{instrument.symbol}", {
            "period": "d", "order": "a", "from": lo.isoformat(), "to": hi.isoformat()})
        bars = [self._bar(r) for r in rows]
        flags: tuple[str, ...] = ()
        if interval is not BarInterval.D1:  # weekly/monthly are always derived locally from daily
            bars, flags = resample(bars, interval), (Flag.DERIVED,)
        src_ts = (datetime.combine(bars[-1].date, datetime.min.time(), tzinfo=UTC)
                  if bars else None)
        return BarSeries(instrument, interval, bars,
                         self._prov(adjusted=True, flags=flags, src_ts=src_ts),
                         currency=instrument.currency)

    @staticmethod
    def _bar(r: dict) -> Bar:
        o, h, lo, c = _f(r.get("open")), _f(r.get("high")), _f(r.get("low")), float(r["close"])
        adj, vol = _f(r.get("adjusted_close")), _f(r.get("volume"))
        flags = []
        if adj is None:
            flags.append(Flag.NO_ADJUSTED_CLOSE)
        if not vol:
            flags.append(Flag.ZERO_VOLUME)
        if None not in (o, h, lo) and not (lo <= min(o, c) and max(o, c) <= h):
            flags.append(Flag.OHLC_INCONSISTENT)
        return Bar(date.fromisoformat(r["date"]), o, h, lo, c, adj, vol, tuple(flags))

    async def get_quote(self, instrument: ProviderInstrument) -> Quote:
        r = await self._get(f"/real-time/{instrument.symbol}")
        ts = datetime.fromtimestamp(int(r["timestamp"]), tz=UTC) if r.get("timestamp") else None
        return Quote(instrument, float(r["close"]), instrument.currency,
                     self._prov(adjusted=False, flags=(Flag.DELAYED,), src_ts=ts),
                     _f(r.get("previousClose")))

    async def get_corporate_actions(self, instrument: ProviderInstrument, start: date,
                                    end: date) -> list[CorporateAction]:
        params = {"from": start.isoformat(), "to": end.isoformat()}
        prov = self._prov(adjusted=False)
        out: list[CorporateAction] = []
        for r in await self._get(f"/div/{instrument.symbol}", params):
            amount = _f(r.get("unadjustedValue"))
            amount = _f(r.get("value")) if amount is None else amount
            out.append(CorporateAction("DIVIDEND", date.fromisoformat(r["date"]), amount=amount,
                                       currency=r.get("currency") or instrument.currency,
                                       provenance=prov))
        for r in await self._get(f"/splits/{instrument.symbol}", params):
            out.append(CorporateAction("SPLIT", date.fromisoformat(r["date"]),
                                       ratio=parse_split(r["split"]), provenance=prov))
        return sorted(out, key=lambda a: a.ex_date)

    async def get_fx(self, base: str, quote: str, start: date, end: date) -> list[FxRate]:
        rows = await self._get(f"/eod/{base}{quote}.FOREX", {
            "period": "d", "order": "a", "from": start.isoformat(), "to": end.isoformat()})
        prov = self._prov(adjusted=False, flags=(Flag.NON_EXCHANGE_PRICE,))
        return [FxRate(base, quote, date.fromisoformat(r["date"]), float(r["close"]), prov)
                for r in rows]

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=NAME, licence_class=self._licence, is_delayed=True, supports_managed_funds=False,
            notes=("Self-serve tiers are personal-use per vendor; commercial rights unconfirmed.",
                   "Weekly/monthly bars are derived locally from daily.",
                   "NZX/ASX/Amsterdam exchange codes unverified; see EXCHANGE_CODES."))


__all__ = ["EXCHANGE_CODES", "EodhdProvider", "eodhd_symbol", "parse_split"]
