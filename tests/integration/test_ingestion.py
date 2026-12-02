import asyncio
import json
from datetime import UTC, date, datetime

import pytest
from app.providers.base import AuthError, RateLimited, TransientError
from app.providers.fixture import FixtureProvider
from app.providers.models import BarInterval, Flag
from app.services import bars as bars_svc
from app.services.ingestion import IngestionService, backoff_seconds, plan_ranges
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from app.services.issues import open_issues


def utc(y, m, d, h=10, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


FRI = utc(2026, 11, 27)      # NZ: Fri 23:00 (after close)
MON = utc(2026, 11, 30)
SAT = utc(2026, 11, 28)


class Spy:
    """Wraps FixtureProvider: records get_bars ranges, can inject failures and latency."""

    name = "fixture"

    def __init__(self, now):
        self.inner = FixtureProvider(now=now)
        self.bar_calls: list[tuple[date, date]] = []
        self.fail: list[Exception] = []
        self.delay = 0.0

    def set_now(self, now):
        self.inner._now = now

    async def resolve(self, m):
        return await self.inner.resolve(m)

    async def get_bars(self, inst, interval, start, end):
        self.bar_calls.append((start, end))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail.pop(0)
        return await self.inner.get_bars(inst, interval, start, end)

    async def get_corporate_actions(self, inst, start, end):
        return await self.inner.get_corporate_actions(inst, start, end)

    async def get_fx(self, base, quote, start, end):
        return await self.inner.get_fx(base, quote, start, end)

    async def search(self, q):
        return await self.inner.search(q)

    async def get_quote(self, inst):
        return await self.inner.get_quote(inst)

    def capabilities(self):
        return self.inner.capabilities()


class Env:
    def __init__(self, conn, now=FRI):
        self.conn, self.now = conn, now
        self.provider = Spy(now)
        self.svc = IngestionService(conn, self.provider, clock=lambda: self.now)

    def advance(self, now):
        self.now = now
        self.provider.set_now(now)

    def add(self, ticker="FPH", sym="FPH.NZ", mic="XNZE", cur="NZD", type_="SHARE", approved=True):
        i = create_investment(self.conn, ImportRow(ticker, type_, cur, ticker, mic),
                              approved_status="approved" if approved else "pending")
        if type_ != "FX":
            set_provider_mapping(self.conn, i, "fixture", sym)
        return i


@pytest.fixture
def env(conn):
    return Env(conn)


S = date(2026, 6, 1)


async def test_first_fetch_then_cache_hit(env):
    inv = env.add()
    r = await env.svc.ensure_bars(inv, S)
    assert r.status == "fetched" and r.bars_written > 100 and len(env.provider.bar_calls) == 1
    again = await env.svc.ensure_bars(inv, S)
    assert again.status == "up_to_date" and len(env.provider.bar_calls) == 1


async def test_only_missing_tail_is_fetched_next_session(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    env.advance(MON)
    r = await env.svc.ensure_bars(inv, S)
    assert r.status == "fetched" and env.provider.bar_calls[-1] == (date(2026, 11, 27), date(2026, 11, 30))
    assert r.bars_written == 2          # overlap day refreshed + the new session


async def test_backfill_fetches_only_the_older_range(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, date(2026, 6, 1))
    await env.svc.ensure_bars(inv, date(2026, 3, 2))
    assert env.provider.bar_calls[-1] == (date(2026, 3, 2), date(2026, 5, 31))


async def test_weekends_and_holidays_are_not_polled(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    n = len(env.provider.bar_calls)
    env.advance(SAT)
    assert (await env.svc.ensure_bars(inv, S)).status == "up_to_date"
    env.advance(utc(2026, 11, 29))
    assert (await env.svc.ensure_bars(inv, S)).status == "up_to_date"
    assert len(env.provider.bar_calls) == n


async def test_nz_holiday_not_polled(conn):
    e = Env(conn, utc(2026, 12, 24))
    inv = e.add()
    await e.svc.ensure_bars(inv, date(2026, 11, 1))
    n = len(e.provider.bar_calls)
    e.advance(utc(2026, 12, 25))           # Christmas Day in NZ
    assert (await e.svc.ensure_bars(inv, date(2026, 11, 1))).status == "up_to_date"
    assert len(e.provider.bar_calls) == n


async def test_not_fetched_before_close_plus_buffer(conn):
    e = Env(conn, utc(2026, 11, 27, 3, 0))  # NZ Fri 16:00 - market not yet closed
    inv = e.add()
    await e.svc.ensure_bars(inv, date(2026, 11, 16))
    last = conn.execute("SELECT MAX(timestamp) FROM price_observation").fetchone()[0]
    assert last == "2026-11-26"             # today's session is not requested yet


async def test_concurrent_callers_share_one_provider_call(env):
    inv = env.add()
    env.provider.delay = 0.05
    results = await asyncio.gather(*(env.svc.ensure_bars(inv, S) for _ in range(8)))
    assert len(env.provider.bar_calls) == 1
    assert sorted(r.status for r in results).count("fetched") == 1


async def test_rate_limit_backoff_is_persisted_and_escalates(env):
    inv = env.add()
    env.provider.fail = [RateLimited("slow down", retry_after=300)]
    r = await env.svc.ensure_bars(inv, S)
    assert r.status == "failed" and "rate_limited" in r.error
    assert r.backoff_until == "2026-11-27T10:05:00Z"          # honours Retry-After (300s > 60s base)
    n = len(env.provider.bar_calls)
    assert (await env.svc.ensure_bars(inv, S)).status == "backoff" and len(env.provider.bar_calls) == n
    env.advance(utc(2026, 11, 27, 10, 6))
    env.provider.fail = [TransientError("503")]
    r2 = await env.svc.ensure_bars(inv, S)
    assert r2.status == "failed"
    fs = env.conn.execute("SELECT consecutive_failures FROM fetch_state").fetchone()[0]
    assert fs == 2 and backoff_seconds(2) == 120 and backoff_seconds(10) == 3600
    env.advance(utc(2026, 11, 27, 12, 0))
    assert (await env.svc.ensure_bars(inv, S)).status == "fetched"
    assert env.conn.execute("SELECT consecutive_failures, backoff_until FROM fetch_state").fetchone()[:] == (0, None)
    assert not [i for i in open_issues(env.conn) if i["kind"] == "fetch_failure"]


async def test_auth_failure_backs_off_hours_and_raises_error_issue(env):
    inv = env.add()
    env.provider.fail = [AuthError("bad key")]
    r = await env.svc.ensure_bars(inv, S)
    assert r.backoff_until == "2026-11-27T16:00:00Z"
    issue = open_issues(env.conn)[0]
    assert issue["kind"] == "fetch_failure" and issue["severity"] == "error" and "bad key" in issue["detail"]


async def test_failure_leaves_coverage_unchanged_and_data_stale_not_filled(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    before = env.conn.execute("SELECT COUNT(*) FROM price_observation").fetchone()[0]
    env.advance(MON)
    env.provider.fail = [TransientError("down")]
    await env.svc.ensure_bars(inv, S)
    assert env.conn.execute("SELECT COUNT(*) FROM price_observation").fetchone()[0] == before
    res = bars_svc.get_bars(env.conn, inv, BarInterval.D1, S, date(2026, 11, 30), source="fixture", now=MON)
    assert res.freshness.status == "stale" and res.freshness.fetch_failing
    assert res.bars[-1].date == date(2026, 11, 27)                  # nothing invented for Monday
    assert Flag.STALE in res.provenance["quality_flags"]
    env.svc.evaluate_quality(inv)
    assert any(i["kind"] == "stale" for i in open_issues(env.conn))


async def test_gaps_are_marked_not_filled(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    env.conn.execute("DELETE FROM price_observation WHERE timestamp IN ('2026-09-02','2026-09-03')")
    res = bars_svc.get_bars(env.conn, inv, BarInterval.D1, S, date(2026, 11, 27), source="fixture", now=FRI)
    assert res.gaps == [date(2026, 9, 2), date(2026, 9, 3)]
    assert date(2026, 9, 2) not in {b.date for b in res.bars}
    assert Flag.GAP in res.provenance["quality_flags"]


async def test_weekly_and_monthly_are_derived_from_stored_daily(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    d = bars_svc.get_bars(env.conn, inv, BarInterval.D1, date(2026, 9, 1), date(2026, 9, 30), source="fixture", now=FRI)
    m = bars_svc.get_bars(env.conn, inv, BarInterval.M1, date(2026, 9, 1), date(2026, 9, 30), source="fixture", now=FRI)
    assert len(m.bars) == 1 and m.bars[0].close == d.bars[-1].close
    assert Flag.DERIVED in m.provenance["quality_flags"]
    assert env.conn.execute("SELECT COUNT(*) FROM price_observation WHERE interval<>'1d'").fetchone()[0] == 0
    assert len(env.provider.bar_calls) == 1                         # no extra provider calls


async def test_provenance_stored_on_every_row(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    r = env.conn.execute("SELECT * FROM price_observation LIMIT 1").fetchone()
    assert (r["source"], r["licence_class"], r["is_adjusted"], r["is_delayed"]) == ("fixture", "fixture", 1, 1)
    assert r["retrieved_at"] and r["source_timestamp"] and Flag.FIXTURE in json.loads(r["quality_flags"])


async def test_corporate_actions_ingested(conn):
    e = Env(conn)
    inv = e.add("NVDA", "NVDA.US", "XNAS", "USD")
    await e.svc.ensure_bars(inv, date(2024, 5, 1))
    split = conn.execute("SELECT ratio FROM corporate_action WHERE action_type='SPLIT'").fetchone()
    assert split["ratio"] == 10.0


async def test_fx_ingested_to_fx_rate(conn):
    e = Env(conn)
    fx = e.add("NZDUSD", None, None, "USD", "FX")
    r = await e.svc.ensure_bars(fx, date(2026, 10, 1))
    assert r.status == "fetched" and conn.execute("SELECT COUNT(*) FROM fx_rate").fetchone()[0] > 30
    assert conn.execute("SELECT COUNT(*) FROM price_observation").fetchone()[0] == 0


async def test_refresh_due_only_touches_approved_mapped_and_is_idle_on_weekends(env):
    a = env.add("FPH", "FPH.NZ")
    env.add("AIA", "AIA.NZ", approved=False)
    nomap = create_investment(env.conn, ImportRow("MEL", "SHARE", "NZD", "MEL", "XNZE"), approved_status="approved")
    out = await env.svc.refresh_due()
    assert set(out) == {a} and nomap not in out
    n = env.provider.bar_calls.copy()
    env.advance(SAT)
    out2 = await env.svc.refresh_due()
    assert out2[a].status == "up_to_date" and env.provider.bar_calls == n


async def test_missing_mapping_raises_issue(env):
    inv = create_investment(env.conn, ImportRow("MEL", "SHARE", "NZD", "MEL", "XNZE"))
    assert (await env.svc.ensure_bars(inv, S)).status == "no_mapping"
    assert open_issues(env.conn)[0]["kind"] == "no_mapping"


async def test_funds_are_not_fetched(env):
    f = create_investment(env.conn, ImportRow("A Fund", "FUND", "NZD", "AF"))
    assert (await env.svc.ensure_bars(f, S)).status == "skipped" and not env.provider.bar_calls


async def test_other_sources_are_never_mixed_in(env):
    inv = env.add()
    await env.svc.ensure_bars(inv, S)
    env.conn.execute("UPDATE price_observation SET source='eodhd' WHERE timestamp='2026-11-27'")
    res = bars_svc.get_bars(env.conn, inv, BarInterval.D1, S, date(2026, 11, 27), source="fixture", now=FRI)
    assert date(2026, 11, 27) not in {b.date for b in res.bars}


def test_plan_ranges_pure():
    nz = "XNZE"
    assert plan_ranges(nz, None, date(2026, 11, 2), date(2026, 11, 6)) == [(date(2026, 11, 2), date(2026, 11, 6))]
    cov = (date(2026, 11, 2), date(2026, 11, 6))
    assert plan_ranges(nz, cov, date(2026, 11, 2), date(2026, 11, 6)) == []
    assert plan_ranges(nz, cov, date(2026, 11, 2), date(2026, 11, 8)) == []                       # weekend only
    assert plan_ranges(nz, cov, date(2026, 11, 2), date(2026, 11, 9)) == [(date(2026, 11, 6), date(2026, 11, 9))]
    assert plan_ranges(nz, cov, date(2026, 10, 26), date(2026, 11, 6)) == [(date(2026, 10, 26), date(2026, 11, 1))]
