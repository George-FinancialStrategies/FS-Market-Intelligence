"""Watchlist CSV export, and CSV / XLSX / TradingView TXT import.

An import only REFERENCES investments that are already in the investment master. It never creates one, and it
never guesses: a symbol that is missing is reported as unmatched, one that fits several investments as
ambiguous, and a ticker that exists only on a different venue is NOT matched to the wrong market.
`dry_run` runs the real logic and rolls it back, so the preview is exactly what an import would do.

TradingView TXT ("Export list") is comma- and/or newline-separated symbols like  NZX:FPH,ASX:CBA,NASDAQ:MSFT,
optionally grouped by  ###Section name  markers.
"""
from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, field

from app.services import watchlists as wl
from app.services.audit import audit
from app.services.links import TRADINGVIEW_EXCHANGE
from app.services.tabular import TableError, _decode, read_table, write_csv

MAX_ITEMS = 500
EXPORT_COLUMNS = ["position", "ticker", "name", "type", "venue_mic", "currency", "isin", "approved_status"]
ALIASES = {"symbol": "ticker", "code": "ticker", "exchange": "venue_mic", "mic": "venue_mic", "ccy": "currency"}

_TV_TO_MIC = {prefix: mic for mic, prefix in TRADINGVIEW_EXCHANGE.items()}
# TradingView names a US listing by whichever of NASDAQ/NYSE/AMEX it files it under; our master uses the MIC.
# Treat the US venues (and Euronext) as one group when matching, but never cross to a different market.
_GROUPS = [{"XNAS", "XNYS", "ARCX"}, {"XAMS", "XPAR", "XBRU", "XLIS"}]
_TV_FX = {"FX", "FX_IDC", "OANDA", "FOREXCOM", "FXCM", "SAXO", "PEPPERSTONE"}
_TV_US = {"NASDAQ", "NYSE", "AMEX", "ARCA", "NYSEARCA", "BATS", "CBOE"}


@dataclass
class Token:
    line: int
    raw: str
    ticker: str | None = None
    mics: set[str] | None = None
    isin: str | None = None
    fx: bool = False
    section: str | None = None
    problem: str | None = None


@dataclass
class WlRow:
    line: int
    input: str
    status: str                       # added | duplicate | unmatched | ambiguous | rejected
    reason: str = ""
    investment_id: str | None = None
    ticker: str = ""
    name: str = ""
    section: str | None = None


@dataclass
class ListOutcome:
    name: str
    id: int | None = None
    created: bool = False
    added: int = 0


@dataclass
class WlReport:
    dry_run: bool
    format: str
    mode: str
    rows: list[WlRow] = field(default_factory=list)
    lists: list[ListOutcome] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)

    def as_dict(self) -> dict:
        return {"dry_run": self.dry_run, "format": self.format, "mode": self.mode, "total": len(self.rows),
                "added": self.count("added"), "duplicates": self.count("duplicate"), "unmatched": self.count("unmatched"),
                "ambiguous": self.count("ambiguous"), "rejected": self.count("rejected"),
                "lists": [asdict(x) for x in self.lists], "rows": [asdict(r) for r in self.rows]}


# ------------------------------------------------------------------------------------------------ export
def export_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int) -> tuple[str, bytes]:
    row = wl.readable_watchlist(conn, watchlist_id, user_id)
    rows = []
    for r in conn.execute(
            """SELECT i.fs_name, i.type, i.venue_mic, i.currency, i.approved_status, w.position,
                      (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker,
                      (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='ISIN' AND d.valid_to IS NULL LIMIT 1) AS isin
               FROM watchlist_item w JOIN investment i ON i.id=w.investment_id WHERE w.watchlist_id=? ORDER BY w.position""",
            (watchlist_id,)):
        rows.append({"position": r["position"] + 1, "ticker": r["ticker"], "name": r["fs_name"], "type": r["type"],
                     "venue_mic": r["venue_mic"], "currency": r["currency"], "isin": r["isin"], "approved_status": r["approved_status"]})
    return row["name"], write_csv(EXPORT_COLUMNS, rows)


# ------------------------------------------------------------------------------------------------ parsing
def parse_tradingview(text: str) -> list[Token]:
    tokens: list[Token] = []
    section: str | None = None
    for line_no, line in enumerate(text.replace("﻿", "").splitlines(), start=1):
        for part in line.split(","):
            raw = part.strip()
            if not raw:
                continue
            if raw.startswith("###"):
                section = raw.lstrip("#").strip() or None
                continue
            exch, _, sym = raw.rpartition(":")
            exch, sym = exch.strip().upper(), sym.strip()
            t = Token(line_no, raw, section=section)
            if not sym:
                t.problem = "empty symbol"
            elif not exch:
                t.ticker = sym.upper()
            elif exch in _TV_FX:
                t.ticker, t.fx = sym.upper(), True
            elif exch in _TV_TO_MIC:
                t.ticker, t.mics = sym.upper(), {_TV_TO_MIC[exch]}
            elif exch in _TV_US:
                t.ticker, t.mics = sym.upper(), {"XNAS", "XNYS", "ARCX"}
            else:
                t.ticker = sym.upper()
                t.problem = f"TradingView exchange {exch} is not one we map (supported: NZX, ASX, NASDAQ, NYSE, AMEX, EURONEXT, LSE, FX)"
            if t.mics:
                for g in _GROUPS:
                    if t.mics & g:
                        t.mics = set(g)
            tokens.append(t)
    return tokens


def parse_table_tokens(filename: str, content: bytes) -> list[Token]:
    headers, rows = read_table(filename, content, ALIASES)
    if "ticker" not in headers and "isin" not in headers:
        raise TableError("the file needs a ticker (or symbol) column, or an isin column")
    out = []
    for line, r in rows:
        mic = (r.get("venue_mic") or "").upper() or None
        t = Token(line, r.get("ticker") or r.get("isin") or "", (r.get("ticker") or "").upper() or None, {mic} if mic else None,
                  (r.get("isin") or "").upper() or None, (r.get("type") or "").upper() == "FX")
        for g in _GROUPS:
            if t.mics and t.mics & g:
                t.mics = set(g)
        if not t.ticker and not t.isin:
            t.problem = "no ticker or ISIN on this row"
        out.append(t)
    return out


def parse_input(filename: str, content: bytes) -> tuple[str, list[Token]]:
    name = filename.lower()
    if name.endswith(".txt"):
        text = _decode(content)
        if not text.strip():
            raise TableError("the file is empty")
        return "tradingview", parse_tradingview(text)
    return "table", parse_table_tokens(filename, content)


# ------------------------------------------------------------------------------------------------ matching
def resolve(conn: sqlite3.Connection, t: Token) -> tuple[str, sqlite3.Row | None, str]:
    """('matched'|'unmatched'|'ambiguous', investment row, reason). Never creates and never guesses."""
    if t.problem:
        return "unmatched", None, t.problem
    base = ("SELECT i.*, (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker "
            "FROM investment i WHERE i.active=1 AND ")
    if t.isin:
        rows = conn.execute(base + "EXISTS (SELECT 1 FROM identifier x WHERE x.investment_id=i.id AND x.scheme='ISIN' AND x.valid_to IS NULL AND x.value=?)",
                            (t.isin,)).fetchall()
        what = f"ISIN {t.isin}"
    else:
        rows = conn.execute(base + "EXISTS (SELECT 1 FROM identifier x WHERE x.investment_id=i.id AND x.scheme='TICKER' AND x.valid_to IS NULL "
                            "AND upper(x.value)=?)", (t.ticker,)).fetchall()
        if t.fx:
            rows = [r for r in rows if r["type"] == "FX"]
        what = f"ticker {t.ticker}"
    if not rows:
        return "unmatched", None, f"{what} is not in the investment master: add it with the Investment master import first"
    if t.mics:
        narrowed = [r for r in rows if r["venue_mic"] in t.mics]
        if not narrowed:
            venues = ", ".join(sorted({r["venue_mic"] or "no venue" for r in rows}))
            return "unmatched", None, f"{what} exists in the master on {venues}, not on the venue in the file ({'/'.join(sorted(t.mics))}). Not matched"
        rows = narrowed
    if len(rows) > 1:
        venues = ", ".join(f"{r['ticker']} {r['venue_mic'] or ''} {r['currency']}".strip() for r in rows)
        return "ambiguous", None, f"{what} matches {len(rows)} investments ({venues}): add a venue_mic column to choose"
    return "matched", rows[0], ""


# ------------------------------------------------------------------------------------------------ import
def _target_lists(conn, tokens, *, user_id, can_edit_groups, watchlist_id, new_name, split_sections, fmt):
    """[(name, row or None, [tokens])]: where each token will go."""
    if split_sections and fmt == "tradingview":
        groups: dict[str, list[Token]] = {}
        for t in tokens:
            groups.setdefault(t.section or (new_name or "TradingView import"), []).append(t)
        out = []
        for name, ts in groups.items():
            row = conn.execute("SELECT * FROM watchlist WHERE kind='personal' AND owner_user_id=? AND name=?", (user_id, name)).fetchone()
            out.append((name, row, ts))
        return out
    if watchlist_id is not None:
        row = wl.editable_watchlist(conn, watchlist_id, user_id, can_edit_groups)
        return [(row["name"], row, tokens)]
    name = (new_name or "").strip()
    if not name:
        raise wl.WatchlistError("choose an existing list or give the new list a name")
    if len(name) > 80:
        raise wl.WatchlistError("list name must be 1-80 characters")
    row = conn.execute("SELECT * FROM watchlist WHERE kind='personal' AND owner_user_id=? AND name=?", (user_id, name)).fetchone()
    return [(name, row, tokens)]


def import_watchlist(conn: sqlite3.Connection, filename: str, content: bytes, *, user_id: int, can_edit_groups: bool,
                     watchlist_id: int | None = None, new_name: str | None = None, mode: str = "append",
                     dry_run: bool = False, split_sections: bool = False) -> tuple[WlReport, list[str]]:
    """Returns (report, ids of newly added investments, for a background price warm-up)."""
    if mode not in ("append", "replace"):
        raise wl.WatchlistError("mode must be append or replace")
    fmt, tokens = parse_input(filename, content)
    if not tokens:
        raise TableError("no symbols found in the file")
    report = WlReport(dry_run, fmt, mode)
    new_ids: list[str] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        targets = _target_lists(conn, tokens, user_id=user_id, can_edit_groups=can_edit_groups, watchlist_id=watchlist_id,
                                new_name=new_name, split_sections=split_sections, fmt=fmt)
        for name, row, ts in targets:
            created = row is None
            if created:
                cur = conn.execute("INSERT INTO watchlist(name, owner_user_id, kind) VALUES (?,?, 'personal')", (name, user_id))
                list_id, kind = int(cur.lastrowid), "personal"
            else:
                list_id, kind = row["id"], row["kind"]
            if mode == "replace" and not created:
                conn.execute("DELETE FROM watchlist_item WHERE watchlist_id=?", (list_id,))
            have = {r[0] for r in conn.execute("SELECT investment_id FROM watchlist_item WHERE watchlist_id=?", (list_id,))}
            pos = conn.execute("SELECT COALESCE(MAX(position)+1, 0) FROM watchlist_item WHERE watchlist_id=?", (list_id,)).fetchone()[0]
            outcome = ListOutcome(name, list_id, created)
            for t in ts:
                status, inv, reason = resolve(conn, t)
                r = WlRow(t.line, t.raw, status, reason, section=t.section)
                if inv is not None:
                    r.investment_id, r.ticker, r.name = inv["id"], inv["ticker"] or "", inv["fs_name"]
                    if kind == "approved_group" and inv["approved_status"] != "approved":
                        r.status, r.reason = "rejected", "not approved, so it cannot join an approved group"
                    elif inv["id"] in have:
                        r.status, r.reason = "duplicate", "already in the list"
                    elif len(have) >= MAX_ITEMS:
                        r.status, r.reason = "rejected", f"a list can hold at most {MAX_ITEMS} investments"
                    else:
                        conn.execute("INSERT INTO watchlist_item(watchlist_id, investment_id, position) VALUES (?,?,?)", (list_id, inv["id"], pos))
                        have.add(inv["id"])
                        pos += 1
                        outcome.added += 1
                        new_ids.append(inv["id"])
                        r.status = "added"
                report.rows.append(r)
            report.lists.append(outcome)
            if not dry_run:
                audit(conn, "import_watchlist", "watchlist", list_id, user_id,
                      {"file": filename, "added": outcome.added, "mode": mode, "created": created})
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK" if dry_run else "COMMIT")
    return report, ([] if dry_run else new_ids)
