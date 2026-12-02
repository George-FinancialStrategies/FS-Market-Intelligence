"""Performance service: stored data -> comparison series and return/risk tables.

Workflow (from the research report): load total-return-ready series -> convert to NZD (optional) ->
align valuation dates -> normalise to 100 -> return/risk table -> chart + reconciliation metadata.
Missing observations are never filled; a stale series limits the common window and is reported.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.analytics import performance as pf
from app.providers.models import BarInterval
from app.services import bars as bars_svc
from app.services import calendars
from app.services.funds import fund_freshness
from app.services.links import tradingview_url

BASES = ("total", "price")
CURRENCIES = ("local", "NZD")


class CompareError(ValueError):
    """User-correctable problem (unknown id, no common dates, unsupported type, missing FX)."""


@dataclass
class SeriesData:
    investment_id: str
    name: str
    ticker: str | None
    type: str
    currency: str
    prices: pf.Series
    dividends: pf.Series
    sessions: list[date] | None
    flags: list[str] = field(default_factory=list)
    provenance: dict | None = None
    freshness: dict | None = None
    adjusted_close: pf.Series = field(default_factory=dict)
    periods_per_year: float | None = None
    venue_mic: str | None = None
    # Sessions that should have a bar but do not (and dates dropped for missing FX). Drawn as breaks.
    gap_dates: list[date] = field(default_factory=list)


def _ticker(conn: sqlite3.Connection, investment_id: str) -> str | None:
    r = conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='TICKER' "
                     "AND valid_to IS NULL LIMIT 1", (investment_id,)).fetchone()
    return r["value"] if r else None


def _freshness_dict(f: bars_svc.Freshness) -> dict:
    return {"status": f.status, "is_stale": f.is_stale, "last_bar_date": f.last_bar_date.isoformat()
            if f.last_bar_date else None, "lag_sessions": f.lag_sessions, "reason": f.reason}


def load_series(conn: sqlite3.Connection, investment_id: str, start: date, end: date, *, source: str,
                now: datetime | None = None, buffer_minutes: int = 45) -> SeriesData:
    inv = conn.execute("SELECT * FROM investment WHERE id=?", (investment_id,)).fetchone()
    if inv is None:
        raise CompareError(f"unknown investment {investment_id}")
    if inv["type"] == "FX":
        raise CompareError(f"{inv['fs_name']}: FX pairs are rates, not comparable investments")
    now = now or datetime.now(UTC)
    if inv["type"] == "FUND":
        return _load_fund(conn, inv, start, end, now)
    res = bars_svc.get_bars(conn, investment_id, BarInterval.D1, start, end, source=source, now=now,
                            buffer_minutes=buffer_minutes)
    closes = {b.date: b.close for b in res.bars}
    adj_close = {b.date: b.adjusted_close for b in res.bars if b.adjusted_close}
    acts = conn.execute("SELECT action_type, ex_date, amount, ratio FROM corporate_action WHERE "
                        "investment_id=? AND source=? AND ex_date BETWEEN ? AND ?",
                        (investment_id, source, start.isoformat(), end.isoformat())).fetchall()
    divs = {date.fromisoformat(a["ex_date"]): (a["amount"] or 0.0) for a in acts
            if a["action_type"] == "DIVIDEND" and a["amount"]}
    splits = [(date.fromisoformat(a["ex_date"]), a["ratio"]) for a in acts if a["action_type"] == "SPLIT"]
    adj = pf.split_adjust(closes, divs, splits)
    prices, dividends, ccy = adj.prices, adj.dividends, inv["currency"]
    base_ccy, div = pf.minor_unit(ccy)
    if div != 1.0:    # pence -> pounds before any FX conversion
        prices = {d: v / div for d, v in prices.items()}
        dividends = {d: v / div for d, v in dividends.items()}
        adj_close = {d: v / div for d, v in adj_close.items()}
        ccy = base_ccy
    flags = list(adj.flags)
    if res.gaps:
        flags.append(f"gaps:{len(res.gaps)}")
    if res.freshness.is_stale:
        flags.append("stale")
    mic = inv["venue_mic"] if inv["type"] != "FX" else calendars.FX_MIC
    return SeriesData(investment_id, inv["fs_name"], _ticker(conn, investment_id), inv["type"], ccy,
                      prices, dividends, calendars.sessions(mic, start, end), flags, res.provenance,
                      _freshness_dict(res.freshness), adj_close, venue_mic=inv["venue_mic"],
                      gap_dates=list(res.gaps))


def _load_fund(conn: sqlite3.Connection, inv: sqlite3.Row, start: date, end: date, now: datetime) -> SeriesData:
    rows = conn.execute(
        """SELECT valuation_date, nav, distribution, source, source_document, imported_at FROM fund_nav
           WHERE investment_id=? AND quality_status='ok' AND valuation_date BETWEEN ? AND ?
           ORDER BY valuation_date, imported_at DESC""", (inv["id"], start.isoformat(), end.isoformat())).fetchall()
    prices: pf.Series = {}
    divs: pf.Series = {}
    sources: dict[str, set[str]] = {}
    for r in rows:                      # newest import wins per valuation date
        d = date.fromisoformat(r["valuation_date"])
        sources.setdefault(r["valuation_date"], set()).add(r["source"])
        if d not in prices:
            prices[d] = r["nav"]
            if r["distribution"]:
                divs[d] = r["distribution"]
    flags = ["fund_nav"]
    if any(len(s) > 1 for s in sources.values()):
        flags.append("multiple_sources")
    fresh = fund_freshness(conn, inv["id"], now.date())
    if fresh["is_stale"]:
        flags.append("stale")
    last = rows[-1] if rows else None
    prov = None
    if last:
        prov = {"source": last["source"], "source_document": last["source_document"],
                "retrieved_at": last["imported_at"], "source_timestamp": last["valuation_date"],
                "licence_class": "manual_import", "is_adjusted": False, "is_delayed": True,
                "quality_flags": sorted(flags)}
    return SeriesData(inv["id"], inv["fs_name"], _ticker(conn, inv["id"]), "FUND", inv["currency"], prices,
                      divs, None, flags, prov, {"status": fresh["status"], "is_stale": fresh["is_stale"],
                      "last_bar_date": fresh["last_valuation_date"], "lag_sessions": None,
                      "reason": f"last valuation {fresh['last_valuation_date']} is {fresh['age_days']} days old "
                                f"(threshold {fresh['stale_after_days']})" if fresh["is_stale"] else None},
                      {}, pf.infer_periods_per_year(sorted(prices)) if len(prices) > 1 else None)


def load_fx(conn: sqlite3.Connection, ccy: str, start: date, end: date, source: str) -> pf.Series:
    """NZD value of one unit of `ccy`, per day, from stored fx_rate rows."""
    pairs: dict[tuple[str, str], pf.Series] = {}
    for base, quote in (("NZD", ccy), (ccy, "NZD")):
        rows = conn.execute("SELECT date, rate FROM fx_rate WHERE base=? AND quote=? AND source=? "
                            "AND date BETWEEN ? AND ?", (base, quote, source, start.isoformat(),
                                                         end.isoformat())).fetchall()
        if rows:
            pairs[(base, quote)] = {date.fromisoformat(r["date"]): r["rate"] for r in rows}
    try:
        return pf.nzd_per_unit_from_pair(ccy, pairs)
    except pf.MissingFx:
        raise CompareError(f"no NZD/{ccy} FX data stored: add the pair to the investment master and refresh") from None


def compare(conn: sqlite3.Connection, investment_ids: list[str], start: date, end: date, *, source: str,
            basis: str = "total", currency: str = "local", now: datetime | None = None,
            buffer_minutes: int = 45) -> dict:
    if basis not in BASES or currency not in CURRENCIES:
        raise CompareError(f"basis must be one of {BASES} and currency one of {CURRENCIES}")
    if not investment_ids:
        raise CompareError("choose at least one investment")
    if len(set(investment_ids)) != len(investment_ids):
        raise CompareError("duplicate investment in comparison")
    now = now or datetime.now(UTC)
    warnings: list[str] = []
    loaded: list[tuple[SeriesData, pf.Series, pf.Series]] = []
    fx_notes: dict[str, str] = {}
    for iid in investment_ids:
        s = load_series(conn, iid, start, end, source=source, now=now, buffer_minutes=buffer_minutes)
        tr = pf.total_return_index(s.prices, s.dividends)
        prices = s.prices
        if currency == "NZD" and s.currency != "NZD":
            fx = load_fx(conn, s.currency, start, end, source)
            prices, dropped = pf.to_nzd(prices, fx)
            tr, dropped_tr = pf.to_nzd(tr, fx)
            if dropped or dropped_tr:
                s.gap_dates = sorted(set(s.gap_dates) | set(dropped) | set(dropped_tr))
                s.flags.append(f"fx_missing:{len(set(dropped) | set(dropped_tr))}")
                warnings.append(f"{s.name}: {len(set(dropped) | set(dropped_tr))} observation(s) dropped "
                                f"because no NZD/{s.currency} rate exists for that date")
            fx_notes[iid] = f"NZD/{s.currency}"
        if s.freshness and s.freshness["is_stale"]:
            warnings.append(f"{s.name}: stale. {s.freshness['reason']}")
        if s.adjusted_close and currency == "local":
            div_, ok = pf.crosscheck_adjusted(tr, s.adjusted_close)
            if not ok:
                s.flags.append("adjusted_close_mismatch")
                warnings.append(f"{s.name}: total return differs from provider adjusted_close by {div_:.2%}; "
                                "check the split/dividend ledger")
        loaded.append((s, prices, tr))

    basis_series = {s.investment_id: (tr if basis == "total" else prices) for s, prices, tr in loaded}
    common = pf.common_dates(list(basis_series.values()), start, end)
    if len(common) < 2:
        raise CompareError("the selected investments share fewer than two observation dates in this range")
    base_d, end_d = common[0], common[-1]
    lasts = {s.investment_id: max(d for d in basis_series[s.investment_id] if d <= end)
             for s, _, _ in loaded}
    latest = max(lasts.values())
    if (latest - end_d).days > 4:       # more than a weekend/holiday: a series is stale or short
        limiting = [s.name for s, _, _ in loaded if lasts[s.investment_id] == end_d]
        warnings.append(f"Window ends {end_d.isoformat()} (latest data is {latest.isoformat()}) "
                        f"because {', '.join(limiting) or 'a series'} has no later observation")

    clipped = {k: {d: v for d, v in ser.items() if base_d <= d <= end_d} for k, ser in basis_series.items()}
    dates, cols = pf.align_for_chart(clipped, base_d)
    table, meta, out_series = [], [], []
    for s, prices, tr in loaded:
        row = pf.risk_row(prices, tr, base_d, end_d, sessions=s.sessions, periods_per_year=s.periods_per_year)
        sid = s.investment_id
        out_series.append({"investment_id": sid, "name": s.name, "ticker": s.ticker, "values": cols[sid],
                           "gap_dates": [d.isoformat() for d in sorted(set(s.gap_dates)) if base_d <= d <= end_d]})
        table.append({"investment_id": sid, "name": s.name, "ticker": s.ticker,
                      "type": s.type, "tradingview_url": tradingview_url(s.ticker, s.venue_mic, s.type),
                      "local_currency": s.currency, "base_date": _iso(row.base_date),
                      "end_date": _iso(row.end_date), "observations": row.observations,
                      "price_return": row.price_return, "total_return": row.total_return,
                      "annualised_return": row.annualised_total_return, "volatility": row.volatility,
                      "max_drawdown": row.max_drawdown, "drawdown_peak": _iso(row.drawdown_peak),
                      "drawdown_trough": _iso(row.drawdown_trough), "flags": s.flags + row.flags})
        meta.append({"investment_id": sid, "type": s.type, "provenance": s.provenance,
                     "freshness": s.freshness, "fx": fx_notes.get(sid)})
    return {"currency": currency, "basis": basis,
            "window": {"base_date": base_d.isoformat(), "end_date": end_d.isoformat(),
                       "requested_start": start.isoformat(), "requested_end": end.isoformat()},
            "dates": [d.isoformat() for d in dates], "series": out_series, "table": table,
            "meta": meta, "warnings": warnings}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None

