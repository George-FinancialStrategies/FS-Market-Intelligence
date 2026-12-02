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

import csv
import io
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from app.db.connection import transaction
from app.services.audit import audit

CADENCE_STALE_DAYS = {"daily": 4, "weekly": 10, "monthly": 40, "quarterly": 100}
_NZ_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


@dataclass
class ImportReport:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: list[tuple[int, str]] = field(default_factory=list)   # (row number, reason)

    @property
    def ok(self) -> bool:
        return not self.rejected


def parse_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if m := _NZ_DATE.match(s):
        return date(int(m[3]), int(m[2]), int(m[1]))
    return date.fromisoformat(s)


def read_rows(filename: str, content: bytes) -> list[dict[str, object]]:
    suffix = Path(filename).suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [str(h).strip().lower() if h is not None else "" for h in next(it, [])]
        return [dict(zip(head, r, strict=False)) for r in it if any(c is not None for c in r)]
    if suffix in (".csv", ".txt"):
        text = content.decode("utf-8-sig")
        return [{(k or "").strip().lower(): v for k, v in r.items()}
                for r in csv.DictReader(io.StringIO(text))]
    raise ValueError("unsupported file type: use .csv or .xlsx")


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
                today: date | None = None) -> ImportReport:
    """All-or-nothing per valid row; bad rows are reported, never silently dropped."""
    today = today or date.today()
    rep = ImportReport()
    seen: dict[tuple[str, str, str], float] = {}
    with transaction(conn):
        for n, r in enumerate(read_rows(filename, content), start=2):   # row 1 = header
            def bad(reason: str, n: int = n) -> None:
                rep.rejected.append((n, reason))

            fund_key = str(r.get("fund") or "").strip()
            source = str(r.get("source") or default_source or "").strip()
            doc = str(r.get("source_document") or default_document or "").strip()
            if not fund_key:
                bad("missing fund"); continue
            if not source or not doc:
                bad("provenance required: source and source_document"); continue
            try:
                vdate = parse_date(r.get("valuation_date"))
            except (ValueError, TypeError):
                bad(f"unreadable valuation_date {r.get('valuation_date')!r}"); continue
            if vdate > today:
                bad(f"valuation_date {vdate} is in the future"); continue
            try:
                nav = float(r.get("nav"))
                dist_raw = r.get("distribution")
                dist = None if dist_raw in (None, "") else float(dist_raw)
            except (ValueError, TypeError):
                bad("nav/distribution is not a number"); continue
            if nav <= 0 or (dist is not None and dist < 0):
                bad("nav must be > 0 and distribution >= 0"); continue
            inv = find_fund(conn, fund_key)
            if inv is None:
                bad(f"unknown or ambiguous fund {fund_key!r} (add it to the investment master first)")
                continue
            key = (inv, vdate.isoformat(), source)
            if key in seen:
                if seen[key] != nav:
                    bad("conflicting duplicate row for the same fund, date and source")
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
                audit(conn, "nav_revised", "fund_nav", f"{inv}:{vdate}", user_id,
                      {"old": old["nav"], "new": nav, "source": source})
            else:
                rep.inserted += 1
        audit(conn, "import_fund_nav", "fund_nav", filename, user_id,
              {"inserted": rep.inserted, "updated": rep.updated, "unchanged": rep.unchanged,
               "rejected": len(rep.rejected)})
    return rep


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
