"""Managed-fund NAV import (CSV/XLSX) with provenance, and per-fund stale thresholds.

Managed funds are a separate data class from exchange prices. NAVs come from files supplied by the
fund manager or an adviser data file. This module never scrapes manager websites.

Columns (header names are case-insensitive):
  fund            ticker, ISIN, investment id or exact FS name
  valuation_date  YYYY-MM-DD or D/M/YYYY (NZ order); Excel date cells are fine
  nav             unit price
  distribution    optional, per unit
  source          who supplied it (required unless a default is passed)
  source_document the file/factsheet it came from (required unless a default is passed)
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime

from app.services.audit import audit
from app.services.tabular import read_table

CADENCE_STALE_DAYS = {"daily": 4, "weekly": 10, "monthly": 40, "quarterly": 100}
_NZ_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


@dataclass
class ImportReport:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: list[tuple[int, str]] = field(default_factory=list)   # (row number, reason)
    dry_run: bool = False
    total: int = 0

    @property
    def ok(self) -> bool:
        return not self.rejected

    def as_dict(self) -> dict:
        return {"dry_run": self.dry_run, "total": self.total, "inserted": self.inserted, "updated": self.updated,
                "unchanged": self.unchanged, "rejected": [{"line": n, "reason": r} for n, r in self.rejected]}


ALIASES = {"unit price": "nav", "price": "nav", "unit_price": "nav", "date": "valuation_date", "valuation date": "valuation_date",
           "symbol": "fund", "ticker": "fund", "isin": "fund", "name": "fund", "fund name": "fund",
           "source document": "source_document", "document": "source_document", "dist": "distribution"}


def parse_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if m := _NZ_DATE.match(s):
        return date(int(m[3]), int(m[2]), int(m[1]))
    return date.fromisoformat(s)


def find_fund(conn: sqlite3.Connection, key: str) -> str | None:
    key = key.strip()
    for sql in ("SELECT id FROM investment WHERE id=? AND type='FUND'",
                ("SELECT i.id FROM investment i JOIN identifier d ON d.investment_id=i.id "
                 "WHERE d.value=? AND d.valid_to IS NULL AND d.scheme IN ('TICKER','ISIN') "
                 "AND i.type='FUND'"),
                "SELECT id FROM investment WHERE lower(fs_name)=lower(?) AND type='FUND'"):
        rows = conn.execute(sql, (key,)).fetchall()
        if len(rows) == 1:
            return rows[0][0]
        if len(rows) > 1:
            return None   # ambiguous: refuse rather than guess
    return None


def set_fund_policy(conn: sqlite3.Connection, investment_id: str, cadence: str = "daily",
                    stale_after_days: int | None = None) -> None:
    if cadence not in CADENCE_STALE_DAYS:
        raise ValueError(f"cadence must be one of {sorted(CADENCE_STALE_DAYS)}")
    days = stale_after_days if stale_after_days is not None else CADENCE_STALE_DAYS[cadence]
    if days <= 0:
        raise ValueError("stale_after_days must be positive")
    conn.execute(
        """INSERT INTO fund_policy(investment_id, expected_cadence, stale_after_days) VALUES (?,?,?)
           ON CONFLICT(investment_id) DO UPDATE SET expected_cadence=excluded.expected_cadence,
           stale_after_days=excluded.stale_after_days""", (investment_id, cadence, days))


def import_navs(conn: sqlite3.Connection, filename: str, content: bytes, *, user_id: int | None = None,
                default_source: str | None = None, default_document: str | None = None,
                today: date | None = None, dry_run: bool = False) -> ImportReport:
    """Every good row is saved and every bad row is reported with its line number; none is silently dropped.

    `dry_run` runs the real logic inside a transaction and rolls it back, so a preview is exactly what an import
    would do.
    """
    today = today or date.today()
    _, table = read_table(filename, content, ALIASES)
    rep = ImportReport(dry_run=dry_run, total=len(table))
    seen: dict[tuple[str, str, str], float] = {}
    conn.execute("BEGIN IMMEDIATE")
    try:
        for n, r in table:
            fund_key = (r.get("fund") or "").strip()
            source = (r.get("source") or default_source or "").strip()
            doc = (r.get("source_document") or default_document or "").strip()
            if not fund_key:
                rep.rejected.append((n, "missing fund"))
                continue
            if not source or not doc:
                rep.rejected.append((n, "provenance required: source and source_document"))
                continue
            try:
                vdate = parse_date(r.get("valuation_date"))
            except (ValueError, TypeError):
                rep.rejected.append((n, f"unreadable valuation_date {r.get('valuation_date')!r}"))
                continue
            if vdate > today:
                rep.rejected.append((n, f"valuation_date {vdate} is in the future"))
                continue
            try:
                nav = float(r.get("nav"))
                dist_raw = r.get("distribution")
                dist = None if dist_raw in (None, "") else float(dist_raw)
            except (ValueError, TypeError):
                rep.rejected.append((n, "nav/distribution is not a number"))
                continue
            if nav <= 0 or (dist is not None and dist < 0):
                rep.rejected.append((n, "nav must be > 0 and distribution >= 0"))
                continue
            inv = find_fund(conn, fund_key)
            if inv is None:
                rep.rejected.append((n, f"unknown or ambiguous fund {fund_key!r} (add it to the investment master first)"))
                continue
            key = (inv, vdate.isoformat(), source)
            if key in seen:
                if seen[key] != nav:
                    rep.rejected.append((n, "conflicting duplicate row for the same fund, date and source"))
                continue
            seen[key] = nav
            old = conn.execute("SELECT nav FROM fund_nav WHERE investment_id=? AND valuation_date=? "
                               "AND source=?", (inv, vdate.isoformat(), source)).fetchone()
            if old and old["nav"] == nav:
                rep.unchanged += 1
                continue
            conn.execute(
                """INSERT INTO fund_nav(investment_id, valuation_date, nav, distribution, source,
                   source_document, imported_by) VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(investment_id, valuation_date, source) DO UPDATE SET nav=excluded.nav,
                   distribution=excluded.distribution, source_document=excluded.source_document,
                   imported_by=excluded.imported_by, imported_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')""",
                (inv, vdate.isoformat(), nav, dist, source, doc, user_id))
            if old:
                rep.updated += 1
                audit(conn, "nav_revised", "fund_nav", f"{inv}:{vdate}", user_id, {"old": old["nav"], "new": nav, "source": source})
            else:
                rep.inserted += 1
        if not dry_run:
            audit(conn, "import_fund_nav", "fund_nav", filename, user_id,
                  {"inserted": rep.inserted, "updated": rep.updated, "unchanged": rep.unchanged, "rejected": len(rep.rejected)})
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK" if dry_run else "COMMIT")
    return rep


def list_funds(conn: sqlite3.Connection, today: date | None = None) -> list[dict]:
    """Every active managed fund with its latest valuation, freshness and stale threshold."""
    out = []
    for f in conn.execute(
            """SELECT i.id, i.fs_name, i.currency, i.manager, i.approved_status,
                      (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker
               FROM investment i WHERE i.type='FUND' AND i.active=1 ORDER BY lower(i.fs_name)"""):
        last = conn.execute("SELECT valuation_date, nav, source, source_document FROM fund_nav WHERE investment_id=? AND quality_status='ok' "
                            "ORDER BY valuation_date DESC, imported_at DESC LIMIT 1", (f["id"],)).fetchone()
        n = conn.execute("SELECT COUNT(*) FROM fund_nav WHERE investment_id=?", (f["id"],)).fetchone()[0]
        explicit = conn.execute("SELECT 1 FROM fund_policy WHERE investment_id=?", (f["id"],)).fetchone() is not None
        fr = fund_freshness(conn, f["id"], today)
        out.append({"id": f["id"], "ticker": f["ticker"], "name": f["fs_name"], "currency": f["currency"], "manager": f["manager"],
                    "approved_status": f["approved_status"], "nav_count": n,
                    "last": dict(last) if last else None, "freshness": fr, "policy_is_explicit": explicit})
    return out


def nav_history(conn: sqlite3.Connection, investment_id: str, limit: int = 250) -> list[dict]:
    rows = conn.execute(
        "SELECT valuation_date, nav, distribution, source, source_document, quality_status, imported_at FROM fund_nav "
        "WHERE investment_id=? ORDER BY valuation_date DESC, imported_at DESC LIMIT ?", (investment_id, limit)).fetchall()
    return [dict(r) for r in rows]


def fund_freshness(conn: sqlite3.Connection, investment_id: str, today: date | None = None) -> dict:
    """Staleness uses the fund's own threshold, never a market-hours rule."""
    today = today or date.today()
    pol = conn.execute("SELECT expected_cadence, stale_after_days FROM fund_policy WHERE investment_id=?",
                       (investment_id,)).fetchone()
    cadence = pol["expected_cadence"] if pol else "daily"
    limit = pol["stale_after_days"] if pol else CADENCE_STALE_DAYS["daily"]
    last = conn.execute("SELECT MAX(valuation_date) AS d FROM fund_nav WHERE investment_id=?",
                        (investment_id,)).fetchone()["d"]
    if last is None:
        return {"status": "no_data", "last_valuation_date": None, "age_days": None,
                "stale_after_days": limit, "cadence": cadence, "is_stale": True}
    age = (today - date.fromisoformat(last)).days
    return {"status": "stale" if age > limit else "fresh", "last_valuation_date": last,
            "age_days": age, "stale_after_days": limit, "cadence": cadence, "is_stale": age > limit}
