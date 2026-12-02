"""Ingestion and cache.

Behaviour required by the research report:
  * fetch ONLY the missing date range (coverage is tracked in fetch_state);
  * never poll weekends/holidays (ranges with no exchange sessions are skipped);
  * at most one in-flight provider call per (provider, investment, interval);
  * exponential backoff on 429/5xx, persisted so it survives restarts and applies to every caller;
  * missing data is marked stale/gap by the read side, never forward-filled.

fetch_state semantics: oldest_ts / newest_ts are the *covered* range: dates we asked the provider
for and received an answer about (even if some were holidays), not merely the first/last bar.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from app.db.connection import transaction
from app.providers.base import (
    AuthError,
    MarketDataProvider,
    NotFound,
    ProviderError,
    RateLimited,
    TransientError,
)
from app.providers.models import BarInterval, Flag, ProviderMapping
from app.services import calendars
from app.services.bars import compute_freshness, venue_for
from app.services.issues import raise_issue, resolve_issue

HISTORY_START = date(2010, 1, 1)
BACKOFF_BASE_S = 60
BACKOFF_CAP_S = 3600
AUTH_BACKOFF_S = 6 * 3600
NOT_FOUND_BACKOFF_S = 24 * 3600
_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime(_FMT)


@dataclass
class IngestResult:
    status: str        # fetched | up_to_date | backoff | failed | no_mapping | skipped
    bars_written: int = 0
    actions_written: int = 0
    ranges: list[tuple[date, date]] = field(default_factory=list)
    error: str | None = None
    backoff_until: str | None = None


def plan_ranges(mic: str | None, covered: tuple[date, date] | None, want_start: date,
                want_end: date) -> list[tuple[date, date]]:
    """Ranges still needed, trimmed to ranges that contain at least one session."""
    if want_end < want_start:
        return []
    if covered is None:
        return [(want_start, want_end)] if calendars.sessions(mic, want_start, want_end) else []
    c0, c1 = covered
    out: list[tuple[date, date]] = []
    if want_start < c0:
        back_end = c0 - timedelta(days=1)
        if calendars.sessions(mic, want_start, back_end):
            out.append((want_start, back_end))
    if want_end > c1 and calendars.sessions(mic, c1 + timedelta(days=1), want_end):
        out.append((c1, want_end))          # overlap one day so the latest stored bar is refreshed
    return out


def backoff_seconds(failures: int, retry_after: float | None = None) -> float:
    base = min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** max(0, failures - 1))
    return max(base, retry_after or 0)


class IngestionService:
    def __init__(self, conn, provider: MarketDataProvider, *,
                 clock: Callable[[], datetime] | None = None, buffer_minutes: int = 45,
                 concurrency: int = 4):
        self.conn = conn
        self.provider = provider
        self.clock = clock or (lambda: datetime.now(UTC))
        self.buffer = buffer_minutes
        self._inflight: dict[tuple[str, str, str], asyncio.Task] = {}
        self._sem = asyncio.Semaphore(concurrency)
        self.calls = 0     # provider calls made (for tests and monitoring)

    # ------------------------------------------------------------------ public
    async def ensure_bars(self, investment_id: str, start: date | None = None,
                          end: date | None = None, interval: str = "1d") -> IngestResult:
        """Make sure [start, end] is covered, fetching only what is missing."""
        inv_type = venue_for(self.conn, investment_id)[1]
        if inv_type == "FUND":
            return IngestResult("skipped", error="managed funds are imported from files, not fetched")
        key = (self.provider.name, investment_id, interval)
        while True:
            if (task := self._inflight.get(key)) is not None:
                await asyncio.shield(task)            # someone else is fetching: wait, then re-plan
            now = self.clock()
            mic, _, _ = venue_for(self.conn, investment_id)
            want_end = min(end or date.max, calendars.last_completed_session(mic, now, self.buffer))
            want_start = start or HISTORY_START
            if self._backoff_active(investment_id, interval, now):
                return IngestResult("backoff", backoff_until=self._backoff_until(investment_id, interval))
            if not plan_ranges(mic, self._covered(investment_id, interval), want_start, want_end):
                return IngestResult("up_to_date")
            if key in self._inflight:                 # raced with another caller: loop and wait
                continue
            task = asyncio.ensure_future(self._fetch(investment_id, interval, want_start, want_end))
            self._inflight[key] = task
            try:
                return await task
            finally:
                self._inflight.pop(key, None)

    async def refresh_due(self, only_stale: bool = False) -> dict[str, IngestResult]:
        """Scheduler entry point: refresh every approved instrument whose latest session is missing.

        Cheap when nothing is due (no provider calls): weekends/holidays produce no new session,
        so nothing is polled.
        """
        ids = [r["id"] for r in self.conn.execute(
            """SELECT i.id FROM investment i JOIN provider_mapping m ON m.investment_id=i.id AND m.provider=?
               WHERE i.active=1 AND i.approved_status='approved' AND i.type<>'FUND' ORDER BY i.fs_name""",
            (self.provider.name,))]

        async def one(i: str) -> tuple[str, IngestResult]:
            async with self._sem:
                return i, await self.ensure_bars(i)

        out = dict(await asyncio.gather(*(one(i) for i in ids)))
        for i in ids:
            self.evaluate_quality(i)
        return out

    async def refresh_now(self, investment_id: str) -> IngestResult:
        """Manual refresh. Honours an active backoff (does not hammer a rate-limited provider)."""
        return await self.ensure_bars(investment_id)

    def evaluate_quality(self, investment_id: str) -> None:
        """Raise/resolve stale and gap issues from stored data."""
        now = self.clock()
        src = self.provider.name
        last = self.conn.execute(
            "SELECT MAX(timestamp) AS t FROM price_observation WHERE investment_id=? AND interval='1d' "
            "AND source=?", (investment_id, src)).fetchone()["t"]
        fr = compute_freshness(self.conn, investment_id, "1d", src,
                               date.fromisoformat(last) if last else None, now, self.buffer)
        with transaction(self.conn):
            if fr.is_stale:
                raise_issue(self.conn, investment_id, src, "stale", "warning",
                            fr.reason or "stale", now)
            else:
                resolve_issue(self.conn, investment_id, src, "stale", now)

    # ------------------------------------------------------------------ internals
    def _fs(self, investment_id: str, interval: str):
        return self.conn.execute(
            "SELECT * FROM fetch_state WHERE investment_id=? AND interval=? AND provider=?",
            (investment_id, interval, self.provider.name)).fetchone()

    def _covered(self, investment_id: str, interval: str) -> tuple[date, date] | None:
        fs = self._fs(investment_id, interval)
        if fs and fs["oldest_ts"] and fs["newest_ts"]:
            return date.fromisoformat(fs["oldest_ts"]), date.fromisoformat(fs["newest_ts"])
        return None

    def _backoff_until(self, investment_id: str, interval: str) -> str | None:
        fs = self._fs(investment_id, interval)
        return fs["backoff_until"] if fs else None

    def _backoff_active(self, investment_id: str, interval: str, now: datetime) -> bool:
        until = self._backoff_until(investment_id, interval)
        return bool(until and until > _ts(now))

    def _mapping(self, investment_id: str) -> ProviderMapping | None:
        r = self.conn.execute("SELECT * FROM provider_mapping WHERE investment_id=? AND provider=? "
                              "AND status='confirmed'", (investment_id, self.provider.name)).fetchone()
        if r is None:
            return None
        t = self.conn.execute("SELECT type FROM investment WHERE id=?", (investment_id,)).fetchone()["type"]
        return ProviderMapping(r["provider"], r["provider_symbol"], r["venue_mic"], r["currency"],
                               r["isin"], r["share_class"], t)

    async def _fetch(self, investment_id: str, interval: str, want_start: date,
                     want_end: date) -> IngestResult:
        now = self.clock()
        mic, inv_type, currency = venue_for(self.conn, investment_id)
        ranges = plan_ranges(mic, self._covered(investment_id, interval), want_start, want_end)
        mapping = self._mapping(investment_id)
        if mapping is None and inv_type != "FX":
            with transaction(self.conn):
                raise_issue(self.conn, investment_id, self.provider.name, "no_mapping", "error",
                            f"no confirmed {self.provider.name} mapping", now)
            return IngestResult("no_mapping", error="no provider mapping")
        try:
            payloads = []
            for a, b in ranges:
                self.calls += 1
                payloads.append((a, b, await self._pull(investment_id, mapping, inv_type, a, b)))
        except ProviderError as exc:
            return self._record_failure(investment_id, interval, exc, now)

        written = actions = 0
        with transaction(self.conn):
            for a, b, (bars_or_rates, acts, prov_meta) in payloads:
                if inv_type == "FX":
                    written += self._store_fx(bars_or_rates)
                else:
                    written += self._store_bars(investment_id, currency, bars_or_rates, prov_meta, now)
                    actions += self._store_actions(investment_id, acts, now)
            self._advance_coverage(investment_id, interval, ranges, now)
            resolve_issue(self.conn, investment_id, self.provider.name, "fetch_failure", now)
            resolve_issue(self.conn, investment_id, self.provider.name, "no_mapping", now)
        return IngestResult("fetched", written, actions, ranges)

    async def _pull(self, investment_id, mapping, inv_type, a: date, b: date):
        if inv_type == "FX":
            ticker = self.conn.execute(
                "SELECT value FROM identifier WHERE investment_id=? AND scheme='TICKER' AND valid_to IS NULL",
                (investment_id,)).fetchone()["value"]
            rates = await self.provider.get_fx(ticker[:3], ticker[3:6], a, b)
            return rates, [], None
        inst = await self.provider.resolve(mapping)
        series = await self.provider.get_bars(inst, BarInterval.D1, a, b)
        acts = await self.provider.get_corporate_actions(inst, a, b) if inv_type in ("SHARE", "ETF") else []
        return series.bars, acts, series.provenance

    def _store_bars(self, investment_id: str, currency: str, bars, prov, now: datetime) -> int:
        rows = []
        for bar in bars:
            flags = list(bar.quality_flags)
            quality = "suspect" if Flag.OHLC_INCONSISTENT in flags else "ok"
            rows.append((investment_id, bar.date.isoformat(), "1d", bar.open, bar.high, bar.low,
                         bar.close, bar.adjusted_close, bar.volume, currency, prov.source, quality,
                         _ts(now), _ts(prov.retrieved_at),
                         _ts(prov.source_timestamp) if prov.source_timestamp else None,
                         prov.licence_class.value, int(prov.is_adjusted), int(prov.is_delayed),
                         json.dumps(sorted(set(flags) | set(prov.quality_flags)))))
        self.conn.executemany(
            """INSERT INTO price_observation(investment_id, timestamp, interval, open, high, low, close,
               adjusted_close, volume, currency, source, quality_status, ingested_at, retrieved_at,
               source_timestamp, licence_class, is_adjusted, is_delayed, quality_flags)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(investment_id, timestamp, interval, source) DO UPDATE SET
               open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
               adjusted_close=excluded.adjusted_close, volume=excluded.volume,
               quality_status=excluded.quality_status, ingested_at=excluded.ingested_at,
               retrieved_at=excluded.retrieved_at, source_timestamp=excluded.source_timestamp,
               licence_class=excluded.licence_class, is_adjusted=excluded.is_adjusted,
               is_delayed=excluded.is_delayed, quality_flags=excluded.quality_flags""", rows)
        return len(rows)

    def _store_actions(self, investment_id: str, acts, now: datetime) -> int:
        self.conn.executemany(
            """INSERT INTO corporate_action(investment_id, action_type, ex_date, amount, ratio,
               currency, source, retrieved_at) VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(investment_id, action_type, ex_date, source) DO UPDATE SET
               amount=excluded.amount, ratio=excluded.ratio, currency=excluded.currency,
               retrieved_at=excluded.retrieved_at""",
            [(investment_id, a.action_type, a.ex_date.isoformat(), a.amount, a.ratio, a.currency,
              self.provider.name, _ts(now)) for a in acts])
        return len(acts)

    def _store_fx(self, rates) -> int:
        self.conn.executemany(
            """INSERT INTO fx_rate(base, quote, date, rate, source, retrieved_at, source_timestamp,
               licence_class, is_delayed, quality_flags) VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(base, quote, date, source) DO UPDATE SET rate=excluded.rate,
               retrieved_at=excluded.retrieved_at, source_timestamp=excluded.source_timestamp,
               quality_flags=excluded.quality_flags""",
            [(r.base, r.quote, r.date.isoformat(), r.rate, r.provenance.source,
              _ts(r.provenance.retrieved_at),
              _ts(r.provenance.source_timestamp) if r.provenance.source_timestamp else None,
              r.provenance.licence_class.value, int(r.provenance.is_delayed),
              json.dumps(sorted(r.provenance.quality_flags))) for r in rates])
        return len(rates)

    def _advance_coverage(self, investment_id: str, interval: str, ranges, now: datetime) -> None:
        old = self._covered(investment_id, interval)
        lo = min([r[0] for r in ranges] + ([old[0]] if old else []))
        hi = max([r[1] for r in ranges] + ([old[1]] if old else []))
        self.conn.execute(
            """INSERT INTO fetch_state(investment_id, interval, provider, oldest_ts, newest_ts,
               last_attempt_at, last_success_at, backoff_until, consecutive_failures, last_error)
               VALUES (?,?,?,?,?,?,?,NULL,0,NULL)
               ON CONFLICT(investment_id, interval, provider) DO UPDATE SET oldest_ts=excluded.oldest_ts,
               newest_ts=excluded.newest_ts, last_attempt_at=excluded.last_attempt_at,
               last_success_at=excluded.last_success_at, backoff_until=NULL,
               consecutive_failures=0, last_error=NULL""",
            (investment_id, interval, self.provider.name, lo.isoformat(), hi.isoformat(),
             _ts(now), _ts(now)))

    def _record_failure(self, investment_id: str, interval: str, exc: ProviderError,
                        now: datetime) -> IngestResult:
        fs = self._fs(investment_id, interval)
        failures = (fs["consecutive_failures"] if fs else 0) + 1
        if isinstance(exc, AuthError):
            delay, kind, sev = AUTH_BACKOFF_S, "auth", "error"
        elif isinstance(exc, RateLimited):
            delay, kind, sev = backoff_seconds(failures, exc.retry_after), "rate_limited", "warning"
        elif isinstance(exc, NotFound):
            delay, kind, sev = NOT_FOUND_BACKOFF_S, "not_found", "error"
        elif isinstance(exc, TransientError):
            delay, kind, sev = backoff_seconds(failures), "provider_error", "warning"
        else:
            delay, kind, sev = backoff_seconds(failures), "provider_error", "warning"
        until = _ts(now + timedelta(seconds=delay))
        with transaction(self.conn):
            self.conn.execute(
                """INSERT INTO fetch_state(investment_id, interval, provider, last_attempt_at,
                   backoff_until, consecutive_failures, last_error) VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(investment_id, interval, provider) DO UPDATE SET
                   last_attempt_at=excluded.last_attempt_at, backoff_until=excluded.backoff_until,
                   consecutive_failures=excluded.consecutive_failures, last_error=excluded.last_error""",
                (investment_id, interval, self.provider.name, _ts(now), until, failures,
                 f"{kind}: {exc}"))
            raise_issue(self.conn, investment_id, self.provider.name, "fetch_failure", sev,
                        f"{kind}: {exc} (retry after {until})", now)
        return IngestResult("failed", error=f"{kind}: {exc}", backoff_until=until)
