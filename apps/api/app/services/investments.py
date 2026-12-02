"""Investment master: create, versioned identifiers, provider mappings and import matching.

Mapping key = instrument (ISIN) + share class + listing venue + currency.
Fuzzy name matches NEVER auto-merge: they are queued in import_review_queue for a human.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher

from app.db.connection import transaction
from app.services.audit import audit

TYPES = ("SHARE", "ETF", "FUND", "INDEX", "FX")
FUZZY_THRESHOLD = 0.82
_NOISE = {"ltd", "limited", "plc", "inc", "corp", "corporation", "group", "holdings", "the", "nz",
          "co", "company", "fund", "trust", "etf", "of"}


@dataclass(frozen=True)
class ImportRow:
    fs_name: str
    type: str
    currency: str
    ticker: str | None = None
    venue_mic: str | None = None
    isin: str | None = None
    share_class: str | None = None
    asset_class: str | None = None
    sub_asset_class: str | None = None
    style: str | None = None
    manager: str | None = None
    hedging_status: str | None = None


@dataclass(frozen=True)
class Outcome:
    action: str                       # matched | created | queued
    investment_id: str | None = None
    review_id: int | None = None
    reason: str | None = None


def normalise_name(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and ")).split()
    return " ".join(w for w in words if w not in _NOISE)


def name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalise_name(a), normalise_name(b)).ratio()


def create_investment(conn: sqlite3.Connection, row: ImportRow, *, user_id: int | None = None,
                      approved_status: str = "pending") -> str:
    if row.type not in TYPES:
        raise ValueError(f"type must be one of {TYPES}, got {row.type!r}")
    inv_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO investment(id, fs_name, type, asset_class, sub_asset_class, style, manager,
           currency, share_class, venue_mic, hedging_status, approved_status)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (inv_id, row.fs_name.strip(), row.type, row.asset_class, row.sub_asset_class, row.style,
         row.manager, row.currency.upper(), row.share_class, row.venue_mic, row.hedging_status,
         approved_status))
    if row.ticker:
        add_identifier(conn, inv_id, "TICKER", row.ticker, exchange=row.venue_mic, is_primary=True)
    if row.isin:
        add_identifier(conn, inv_id, "ISIN", row.isin.upper())
    audit(conn, "create", "investment", inv_id, user_id, {"fs_name": row.fs_name})
    return inv_id


def add_identifier(conn: sqlite3.Connection, investment_id: str, scheme: str, value: str, *,
                   provider: str | None = None, exchange: str | None = None,
                   valid_from: str | None = None, is_primary: bool = False) -> int:
    cur = conn.execute(
        """INSERT INTO identifier(investment_id, scheme, provider, value, exchange, valid_from, is_primary)
           VALUES (?,?,?,?,?,COALESCE(?, '0001-01-01'),?)""",
        (investment_id, scheme, provider, value, exchange, valid_from, int(is_primary)))
    return int(cur.lastrowid)


def change_ticker(conn: sqlite3.Connection, investment_id: str, new_ticker: str, effective: date,
                  *, user_id: int | None = None) -> None:
    """Close the current ticker identifier and open a new one: history is kept, not overwritten."""
    with transaction(conn):
        old = conn.execute(
            "SELECT id, exchange FROM identifier WHERE investment_id=? AND scheme='TICKER' AND valid_to IS NULL",
            (investment_id,)).fetchone()
        if old is None:
            raise LookupError("investment has no current TICKER identifier")
        conn.execute("UPDATE identifier SET valid_to=?, is_primary=0 WHERE id=?",
                     (effective.isoformat(), old["id"]))
        add_identifier(conn, investment_id, "TICKER", new_ticker, exchange=old["exchange"],
                       valid_from=effective.isoformat(), is_primary=True)
        audit(conn, "ticker_change", "investment", investment_id, user_id, {"to": new_ticker})


def resolve_ticker(conn: sqlite3.Connection, ticker: str, venue_mic: str | None,
                   as_of: date | None = None) -> str | None:
    """Investment id for a ticker as it was on `as_of` (default: current)."""
    d = (as_of or date.today()).isoformat()
    r = conn.execute(
        """SELECT investment_id FROM identifier WHERE scheme='TICKER' AND value=? AND
           COALESCE(exchange,'')=COALESCE(?, '') AND valid_from<=? AND (valid_to IS NULL OR valid_to>?)""",
        (ticker, venue_mic, d, d)).fetchone()
    return r["investment_id"] if r else None


def set_provider_mapping(conn: sqlite3.Connection, investment_id: str, provider: str,
                         provider_symbol: str, *, status: str = "confirmed",
                         notes: str | None = None) -> None:
    inv = conn.execute("SELECT currency, share_class, venue_mic FROM investment WHERE id=?",
                       (investment_id,)).fetchone()
    isin = conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='ISIN' "
                        "AND valid_to IS NULL", (investment_id,)).fetchone()
    conn.execute(
        """INSERT INTO provider_mapping(investment_id, provider, provider_symbol, isin, share_class,
           venue_mic, currency, status, notes) VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(provider, investment_id) DO UPDATE SET provider_symbol=excluded.provider_symbol,
           status=excluded.status, notes=excluded.notes""",
        (investment_id, provider, provider_symbol, isin["value"] if isin else None,
         inv["share_class"], inv["venue_mic"], inv["currency"], status, notes))


def find_exact(conn: sqlite3.Connection, row: ImportRow) -> str | None:
    """Exact mapping-key match: ISIN + share class + venue + currency (else ticker + venue + currency)."""
    cur = row.currency.upper()
    if row.isin:
        r = conn.execute(
            """SELECT i.id FROM investment i JOIN identifier d ON d.investment_id=i.id
               WHERE d.scheme='ISIN' AND d.value=? AND d.valid_to IS NULL
               AND COALESCE(i.share_class,'')=COALESCE(?, '') AND COALESCE(i.venue_mic,'')=COALESCE(?, '')
               AND i.currency=?""", (row.isin.upper(), row.share_class, row.venue_mic, cur)).fetchone()
        if r:
            return r["id"]
    # An ISIN that is not on record yet must not hide an otherwise exact match: a file that adds ISINs to
    # investments we already hold (same ticker, venue, currency) is the same investment, not a lookalike.
    if row.ticker:
        r = conn.execute(
            """SELECT i.id FROM investment i JOIN identifier d ON d.investment_id=i.id
               WHERE d.scheme='TICKER' AND d.value=? AND d.valid_to IS NULL
               AND COALESCE(d.exchange,'')=COALESCE(?, '') AND i.currency=?
               AND COALESCE(i.share_class,'')=COALESCE(?, '')""",
            (row.ticker, row.venue_mic, cur, row.share_class)).fetchone()
        if r:
            return r["id"]
    return None


def best_fuzzy(conn: sqlite3.Connection, row: ImportRow) -> tuple[str, float] | None:
    best: tuple[str, float] | None = None
    for r in conn.execute("SELECT id, fs_name FROM investment WHERE type=? AND active=1", (row.type,)):
        score = name_similarity(row.fs_name, r["fs_name"])
        if score >= FUZZY_THRESHOLD and (best is None or score > best[1]):
            best = (r["id"], score)
    return best


def import_row(conn: sqlite3.Connection, row: ImportRow, *, source_file: str | None = None,
               row_number: int | None = None, user_id: int | None = None) -> Outcome:
    """Exact key -> matched; fuzzy name only -> review queue (no merge); otherwise create."""
    if exact := find_exact(conn, row):
        return Outcome("matched", exact)
    if row.isin and conn.execute(
            "SELECT 1 FROM identifier WHERE scheme='ISIN' AND value=? AND valid_to IS NULL",
            (row.isin.upper(),)).fetchone():
        # Known instrument on a different venue/currency/share class: a new listing, not a duplicate.
        return Outcome("created", create_investment(conn, row, user_id=user_id))
    # FX pairs are identified by their pair code, so similar names ("NZD/USD" vs "NZD/AUD") are
    # different instruments, not possible duplicates.
    fuzzy = None if row.type == "FX" else best_fuzzy(conn, row)
    if fuzzy:
        cid, score = fuzzy
        cur = conn.execute(
            """INSERT INTO import_review_queue(source_file, row_number, row_json,
               candidate_investment_id, match_score, reason) VALUES (?,?,?,?,?,?)""",
            (source_file, row_number, json.dumps(row.__dict__), cid, round(score, 4),
             "fuzzy_name_match: similar name but no exact ISIN/venue/currency key"))
        audit(conn, "queue_review", "import_review_queue", cur.lastrowid, user_id,
              {"candidate": cid, "score": round(score, 4)})
        return Outcome("queued", cid, int(cur.lastrowid), "fuzzy_name_match")
    return Outcome("created", create_investment(conn, row, user_id=user_id))


def resolve_review(conn: sqlite3.Connection, review_id: int, decision: str, user_id: int | None) -> str | None:
    """Human decision: 'merge' (map to the candidate, no new row), 'create' or 'reject'."""
    rv = conn.execute("SELECT * FROM import_review_queue WHERE id=? AND status='open'",
                      (review_id,)).fetchone()
    if rv is None:
        raise LookupError("review item not found or already decided")
    row = ImportRow(**json.loads(rv["row_json"]))
    inv_id = rv["candidate_investment_id"] if decision == "merge" else None
    with transaction(conn):
        if decision == "create":
            inv_id = create_investment(conn, row, user_id=user_id)
        elif decision == "merge":
            if row.isin and not conn.execute(
                    "SELECT 1 FROM identifier WHERE investment_id=? AND scheme='ISIN' AND valid_to IS NULL",
                    (inv_id,)).fetchone():
                add_identifier(conn, inv_id, "ISIN", row.isin.upper())
        elif decision != "reject":
            raise ValueError("decision must be merge, create or reject")
        status = {"merge": "merged", "create": "created", "reject": "rejected"}[decision]
        conn.execute("UPDATE import_review_queue SET status=?, decided_by=?, decided_at=strftime("
                     "'%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (status, user_id, review_id))
        audit(conn, f"review_{decision}", "import_review_queue", review_id, user_id)
    return inv_id
