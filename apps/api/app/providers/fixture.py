"""FixtureProvider: deterministic generated sample data so the whole app runs with no API key.

All data is synthetic (seeded random walks). Every response is labelled licence_class=fixture with
the `fixture_data` quality flag. It exercises splits, dividends, adjusted closes, FX and sessions
from the exchange calendars. It is NOT market data and must never be presented as such.

Raw `close` carries split discontinuities; `adjusted_close` is fully split+dividend adjusted.
"""
from __future__ import annotations

import csv
import hashlib
import random
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

from app.analytics.resample import resample
from app.config import REPO_ROOT
from app.services import calendars

from .base import NotFound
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

NAME = "fixture"
HISTORY_START = date(2015, 1, 1)

# ticker -> (start price, daily vol, annual dividend yield, payments/yr, split (date, ratio) | None)
_PARAMS: dict[str, tuple[float, float, float, int, tuple[date, float] | None]] = {
    "FPH": (12.0, 0.017, 0.012, 2, None), "AIA": (6.0, 0.012, 0.025, 2, None),
    "MEL": (2.5, 0.013, 0.040, 2, None), "CEN": (6.0, 0.011, 0.050, 2, None),
    "MFT": (45.0, 0.016, 0.015, 2, None), "IFT": (3.5, 0.017, 0.010, 2, None),
    "CBA": (80.0, 0.011, 0.040, 2, None), "BHP": (30.0, 0.015, 0.050, 2, None),
    "CSL": (120.0, 0.012, 0.012, 2, None), "VAS": (70.0, 0.008, 0.040, 4, None),
    "MVW": (24.0, 0.009, 0.030, 4, None), "MSFT": (45.0, 0.013, 0.009, 4, None),
    "AAPL": (28.0, 0.014, 0.006, 4, (date(2020, 8, 31), 4.0)),
    "NVDA": (5.0, 0.025, 0.0003, 4, (date(2024, 6, 10), 10.0)),
    "VOO": (170.0, 0.009, 0.015, 4, None), "VT": (55.0, 0.009, 0.017, 4, None),
    "ASML": (90.0, 0.018, 0.009, 2, None),
    # Test-only instrument (not in the test universe): has a 3-session gap for quality checks.
    "TESTGAP": (10.0, 0.01, 0.0, 1, None),
}
_FX_START = {("NZD", "USD"): 0.70, ("NZD", "AUD"): 0.93, ("NZD", "EUR"): 0.60, ("NZD", "GBP"): 0.52,
             ("AUD", "USD"): 0.74, ("EUR", "USD"): 1.10}
_FX_VOL = 0.0045


def _seed(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:8], "big")


def _load_universe() -> dict[str, ProviderInstrument]:
    path = REPO_ROOT / "config" / "test-universe.csv"
    out: dict[str, ProviderInstrument] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            sym = row["eodhd_symbol"] or row["symbol"]
            out[sym] = ProviderInstrument(
                provider=NAME, symbol=sym, name=row["name"], type=row["type"],
                venue_mic=row["venue_mic"] or None, currency=row["currency"],
                isin=row["isin"] or None)
    out["TESTGAP.NZ"] = ProviderInstrument(NAME, "TESTGAP.NZ", "Fixture instrument with a data gap",
                                           "SHARE", "XNZE", "NZD")
    return out


def _ticker(symbol: str) -> str:
    return symbol.split(".")[0]


@lru_cache(maxsize=64)
def _generate(symbol: str, mic: str | None, through: date) -> tuple[list[Bar], list[CorporateAction]]:
    ticker = _ticker(symbol)
    start_px, vol, yld, per_year, split = _PARAMS.get(ticker, (20.0, 0.015, 0.02, 2, None))
    rng = random.Random(_seed("px", symbol))
    sess = calendars.sessions(mic, HISTORY_START, through)

    econ: list[float] = []  # economic (split-continuous) close path
    px = start_px
    for _ in sess:
        px = max(0.05, px * (1 + rng.gauss(0.00015, vol)))
        econ.append(px)

    div_idx: dict[int, float] = {}
    if yld > 0:
        months = [int(12 / per_year * k) + 3 for k in range(per_year)]
        for y in range(HISTORY_START.year, through.year + 1):
            for m in months:
                target = date(y, (m - 1) % 12 + 1, 15)
                i = next((j for j, d in enumerate(sess) if d >= target), None)
                if i is not None and i > 0:
                    div_idx[i] = round(econ[i - 1] * yld / per_year, 4)

    split_idx = None
    if split:
        split_idx = next((j for j, d in enumerate(sess) if d >= split[0]), None)
    ratio = split[1] if split else 1.0

    def raw_factor(i: int) -> float:  # raw prices before the split are `ratio` times the economic price
        return ratio if split_idx is not None and i < split_idx else 1.0

    adj = [1.0] * len(sess)
    factor = 1.0
    for i in range(len(sess) - 1, -1, -1):
        adj[i] = factor
        if i in div_idx:
            factor *= 1 - div_idx[i] / econ[i - 1]

    bars: list[Bar] = []
    for i, d in enumerate(sess):
        sr = raw_factor(i)
        c = econ[i] * sr
        prev = econ[i - 1] * sr if i else c     # previous close restated on today's share basis
        o = prev * (1 + rng.gauss(0, vol / 3))
        h = max(o, c) * (1 + abs(rng.gauss(0, vol / 3)))
        lo = min(o, c) * (1 - abs(rng.gauss(0, vol / 3)))
        v = 0.0 if ticker.startswith("NZD") else float(int(rng.uniform(0.5, 1.5) * 1_000_000 / sr))
        bars.append(Bar(d, round(o, 4), round(h, 4), round(lo, 4), round(c, 4),
                        round(econ[i] * adj[i], 4), v))

    actions = [CorporateAction("DIVIDEND", sess[i], amount=round(a * raw_factor(i), 4))
               for i, a in div_idx.items()]
    if split and split_idx is not None:
        actions.append(CorporateAction("SPLIT", sess[split_idx], ratio=split[1]))
    if ticker == "TESTGAP":
        drop = {len(bars) - 8, len(bars) - 7, len(bars) - 6}
        bars = [b for i, b in enumerate(bars) if i not in drop]
    return bars, sorted(actions, key=lambda a: a.ex_date)


class FixtureProvider:
    name = NAME

    def __init__(self, as_of: date | None = None, now: datetime | None = None):
        self._now = now or datetime.now(UTC)
        self._as_of = as_of
        self._universe = _load_universe()

    def _last_complete_session(self, mic: str | None) -> date:
        if self._as_of:
            return calendars.sessions(mic, self._as_of - timedelta(days=15), self._as_of)[-1]
        local = self._now.astimezone(calendars.timezone(mic or ""))
        today = local.date()
        sess = calendars.sessions(mic, today - timedelta(days=15), today)
        if sess and sess[-1] == today and local.time() < calendars.close_time(mic):
            sess = sess[:-1]
        return sess[-1]

    def _prov(self, *, adjusted: bool, flags: tuple[str, ...] = (),
              src_ts: datetime | None = None) -> Provenance:
        return Provenance(
            source=NAME, retrieved_at=self._now, source_timestamp=src_ts,
            licence_class=LicenceClass.FIXTURE, is_adjusted=adjusted, is_delayed=True,
            quality_flags=tuple(sorted({Flag.FIXTURE, *flags})))

    def _inst(self, symbol: str) -> ProviderInstrument:
        try:
            return self._universe[symbol]
        except KeyError:
            raise NotFound(f"fixture has no symbol {symbol}") from None

    async def search(self, query: str) -> list[ProviderInstrument]:
        q = query.strip().lower()
        if not q:
            return []
        return [i for s, i in self._universe.items()
                if i.type != "FX" and (q in s.lower() or q in i.name.lower())][:25]

    async def resolve(self, mapping: ProviderMapping) -> ProviderInstrument:
        return self._inst(mapping.provider_symbol)

    async def get_bars(self, instrument: ProviderInstrument, interval: BarInterval,
                       start: datetime | date, end: datetime | date) -> BarSeries:
        inst = self._inst(instrument.symbol)
        through = self._last_complete_session(inst.venue_mic)
        bars, _ = _generate(inst.symbol, inst.venue_mic, through)
        lo = start.date() if isinstance(start, datetime) else start
        hi = end.date() if isinstance(end, datetime) else end
        sel = [b for b in bars if lo <= b.date <= hi]
        flags: tuple[str, ...] = ()
        if interval is not BarInterval.D1:
            sel, flags = resample(sel, interval), (Flag.DERIVED,)
        ts = datetime.combine(through, calendars.close_time(inst.venue_mic),
                              tzinfo=calendars.timezone(inst.venue_mic or "")).astimezone(UTC)
        return BarSeries(inst, interval, sel, self._prov(adjusted=True, flags=flags, src_ts=ts),
                         currency=inst.currency)

    async def get_quote(self, instrument: ProviderInstrument) -> Quote:
        inst = self._inst(instrument.symbol)
        series = await self.get_bars(inst, BarInterval.D1, date.today() - timedelta(days=15),
                                     date.today())
        if not series.bars:
            raise NotFound("no recent bars")
        prev = series.bars[-2].close if len(series.bars) > 1 else None
        return Quote(inst, series.bars[-1].close, inst.currency, series.provenance, prev)

    async def get_corporate_actions(self, instrument: ProviderInstrument, start: date,
                                    end: date) -> list[CorporateAction]:
        inst = self._inst(instrument.symbol)
        _, acts = _generate(inst.symbol, inst.venue_mic, self._last_complete_session(inst.venue_mic))
        prov = self._prov(adjusted=False)
        return [CorporateAction(a.action_type, a.ex_date, a.amount, a.ratio, inst.currency, prov)
                for a in acts if start <= a.ex_date <= end]

    async def get_fx(self, base: str, quote: str, start: date, end: date) -> list[FxRate]:
        inverse = False
        if (base, quote) in _FX_START:
            key = (base, quote)
        elif (quote, base) in _FX_START:
            key, inverse = (quote, base), True
        else:
            raise NotFound(f"fixture has no FX pair {base}/{quote}")
        through = self._last_complete_session(calendars.FX_MIC)
        rng = random.Random(_seed("fx", *key))
        rate = _FX_START[key]
        prov = self._prov(adjusted=False)
        out: list[FxRate] = []
        for d in calendars.sessions(calendars.FX_MIC, HISTORY_START, through):
            rate *= 1 + rng.gauss(0, _FX_VOL)
            if start <= d <= end:
                out.append(FxRate(base, quote, d, round(1 / rate if inverse else rate, 6), prov))
        return out

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=NAME, licence_class=LicenceClass.FIXTURE, is_delayed=True,
            notes=("Synthetic data for development and tests; not market data.",))
