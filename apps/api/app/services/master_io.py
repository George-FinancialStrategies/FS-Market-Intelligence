"""Investment master CSV/XLSX export and import.

Import rules
  * Every row is validated; a bad row is reported and skipped, it never aborts the rest.
  * A row whose mapping key (ISIN + share class + venue + currency, or ticker + venue + currency) already exists
    is MATCHED, not duplicated. A row that only resembles an existing name goes to the review queue and is
    NEVER merged automatically. Anything else creates a new investment.
  * New investments are created as `pending`. Approving (or rejecting, or deactivating) is privileged: only an
    approval editor can change those columns; for everyone else they are ignored and the row says so.
  * `dry_run` runs the real logic inside a transaction and rolls it back, so the preview is exactly what an
    import would do.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass, field

from app.services.audit import audit
from app.services.identifiers import valid_isin
from app.services.investments import ImportRow, add_identifier, import_row, set_provider_mapping
from app.services.tabular import read_table, write_csv

TYPES = ("SHARE", "ETF", "FUND", "INDEX", "FX")
STATUSES = ("approved", "pending", "rejected")
HEDGING = ("hedged", "unhedged", "partial", "n/a")
BASE_COLUMNS = ["fs_name", "type", "ticker", "venue_mic", "currency", "share_class", "isin", "asset_class", "sub_asset_class",
                "style", "manager", "hedging_status", "approved_status", "active"]
ALIASES = {"name": "fs_name", "fs name": "fs_name", "symbol": "ticker", "code": "ticker", "exchange": "venue_mic", "mic": "venue_mic",
           "ccy": "currency", "share class": "share_class", "status": "approved_status", "approved": "approved_status",
           "asset class": "asset_class", "sub asset class": "sub_asset_class", "hedging": "hedging_status"}
_BLANK_FILL = ("asset_class", "sub_asset_class", "style", "manager", "hedging_status")
_TRUE, _FALSE = {"1", "true", "yes", "y"}, {"0", "false", "no", "n"}


class RowError(ValueError):
    pass


@dataclass
class RowResult:
    line: int
    status: str                  # created | matched | updated | queued | error
    name: str = ""
    ticker: str = ""
    message: str = ""
    investment_id: str | None = None
    review_id: int | None = None


@dataclass
class ImportReport:
    dry_run: bool
    rows: list[RowResult] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)

    def as_dict(self) -> dict:
        return {"dry_run": self.dry_run, "total": len(self.rows), "created": self.count("created"), "matched": self.count("matched"),
                "updated": self.count("updated"), "queued": self.count("queued"), "errors": self.count("error"),
                "rows": [asdict(r) for r in self.rows]}


# ------------------------------------------------------------------------------------------------ export
def export_master(conn: sqlite3.Connection, status: str = "all") -> bytes:
    where = "WHERE i.approved_status='approved' AND i.active=1" if status == "approved" else ""
    providers = [r[0] for r in conn.execute("SELECT DISTINCT provider FROM provider_mapping ORDER BY provider")]
    cols = BASE_COLUMNS + [f"map_{p}" for p in providers]
    maps: dict[str, dict[str, str]] = {}
    for r in conn.execute("SELECT investment_id, provider, provider_symbol FROM provider_mapping"):
        maps.setdefault(r["investment_id"], {})[r["provider"]] = r["provider_symbol"]
    rows = []
    for r in conn.execute(
            f"""SELECT i.*, (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker,
                       (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='ISIN' AND d.valid_to IS NULL LIMIT 1) AS isin
                FROM investment i {where} ORDER BY lower(i.fs_name), i.type"""):
        row = {c: r[c] for c in BASE_COLUMNS if c not in ("active",)}
        row["active"] = "yes" if r["active"] else "no"
        for p in providers:
            row[f"map_{p}"] = maps.get(r["id"], {}).get(p, "")
        rows.append(row)
    return write_csv(cols, rows)


# ------------------------------------------------------------------------------------------------ import
def _parse(raw: dict[str, str]) -> tuple[ImportRow, dict]:
    g = lambda k: (raw.get(k) or "").strip()
    name = g("fs_name")
    if not name:
        raise RowError("fs_name is required")
    typ = g("type").upper()
    if typ not in TYPES:
        raise RowError(f"type must be one of {', '.join(TYPES)}")
    ccy = g("currency").upper()
    if not (len(ccy) == 3 and ccy.isalpha()):
        raise RowError("currency must be a 3-letter code such as NZD")
    mic = g("venue_mic").upper() or None
    if mic and not (len(mic) == 4 and mic.isalnum()):
        raise RowError("venue_mic must be a 4-character market code such as XNZE")
    if typ in ("SHARE", "ETF") and not mic:
        raise RowError("venue_mic is required for shares and ETFs (for example XNZE, XASX, XNAS)")
    isin = g("isin").upper().replace(" ", "") or None
    if isin and not valid_isin(isin):
        raise RowError(f"ISIN {isin} is not valid (check the characters and check digit)")
    ticker = g("ticker").upper() or None
    if not ticker and not isin:
        raise RowError("a ticker or an ISIN is required to identify the investment")
    hedging = g("hedging_status").lower() or None
    if hedging and hedging not in HEDGING:
        raise RowError(f"hedging_status must be one of {', '.join(HEDGING)}")
    status = g("approved_status").lower() or None
    if status and status not in STATUSES:
        raise RowError(f"approved_status must be one of {', '.join(STATUSES)}")
    active_raw = g("active").lower()
    if active_raw and active_raw not in _TRUE | _FALSE:
        raise RowError("active must be yes or no")
    maps = {k[4:]: g(k) for k in raw if k.startswith("map_") and g(k)}
    row = ImportRow(name, typ, ccy, ticker, mic, isin, g("share_class") or None, g("asset_class") or None,
                    g("sub_asset_class") or None, g("style") or None, g("manager") or None, hedging)
    extras = {"approved_status": status, "active": None if not active_raw else active_raw in _TRUE, "maps": maps}
    return row, extras


def _apply_updates(conn: sqlite3.Connection, inv_id: str, row: ImportRow, extras: dict, can_approve: bool,
                   user_id: int | None) -> tuple[list[str], bool]:
    """Returns (notes for the report, whether anything was actually changed)."""
    cur = conn.execute("SELECT * FROM investment WHERE id=?", (inv_id,)).fetchone()
    notes: list[str] = []
    sets: dict[str, object] = {}
    changed_isin = False
    if row.isin:
        have = [r["value"] for r in conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='ISIN' "
                                                 "AND valid_to IS NULL", (inv_id,))]
        if not have:
            add_identifier(conn, inv_id, "ISIN", row.isin)
            audit(conn, "import_isin", "investment", inv_id, user_id, {"isin": row.isin})
            notes.append(f"ISIN {row.isin} added")
            changed_isin = True
        elif row.isin not in have:
            raise RowError(f"conflict: this investment is already recorded with ISIN {have[0]}, the file says {row.isin}. "
                           "Fix one of them; nothing was changed")
    for col in _BLANK_FILL:
        new = getattr(row, col)
        if new and not cur[col]:
            sets[col] = new
            notes.append(f"{col} filled in")
    st = extras["approved_status"]
    if st and st != cur["approved_status"]:
        if can_approve:
            sets["approved_status"] = st
            notes.append(f"approval {cur['approved_status']} -> {st}")
        else:
            notes.append("approval change ignored: needs an approval editor")
    act = extras["active"]
    if act is not None and int(act) != cur["active"]:
        if can_approve:
            sets["active"] = int(act)
            notes.append("reactivated" if act else "deactivated")
        else:
            notes.append("active change ignored: needs an approval editor")
    if sets:
        cols = ", ".join(f"{k}=?" for k in sets)
        conn.execute(f"UPDATE investment SET {cols}, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
                     (*sets.values(), inv_id))
        audit(conn, "import_update", "investment", inv_id, user_id, {k: v for k, v in sets.items()})
    return notes, bool(sets) or changed_isin


def import_master(conn: sqlite3.Connection, filename: str, content: bytes, *, user_id: int | None, can_approve: bool,
                  dry_run: bool = False) -> ImportReport:
    _, table = read_table(filename, content, ALIASES)
    report = ImportReport(dry_run)
    conn.execute("BEGIN IMMEDIATE")
    try:
        for line, raw in table:
            res = RowResult(line, "error", raw.get("fs_name", ""), raw.get("ticker", ""))
            report.rows.append(res)
            conn.execute("SAVEPOINT import_row")
            try:
                row, extras = _parse(raw)
                res.name, res.ticker = row.fs_name, row.ticker or ""
                out = import_row(conn, row, source_file=filename, row_number=line, user_id=user_id)
                res.investment_id, res.review_id = out.investment_id, out.review_id
                if out.action == "queued":
                    res.status = "queued"
                    res.message = ("looks like an existing investment but the key differs: sent to the review queue, not merged "
                                   "(approval and mapping columns are not carried through review)")
                else:
                    notes: list[str] = []
                    changed = False
                    if out.action == "created":
                        want = extras["approved_status"]
                        if want and want != "pending":
                            if can_approve:
                                conn.execute("UPDATE investment SET approved_status=? WHERE id=?", (want, out.investment_id))
                                notes.append(f"created as {want}")
                            else:
                                notes.append("created as pending: approval needs an approval editor")
                        if extras["active"] is False:
                            if can_approve:
                                conn.execute("UPDATE investment SET active=0 WHERE id=?", (out.investment_id,))
                            else:
                                notes.append("active change ignored: needs an approval editor")
                    else:
                        upd, changed = _apply_updates(conn, out.investment_id, row, extras, can_approve, user_id)
                        notes += upd
                    for provider, symbol in extras["maps"].items():
                        set_provider_mapping(conn, out.investment_id, provider, symbol)
                        notes.append(f"{provider} symbol {symbol}")
                    res.status = "created" if out.action == "created" else ("updated" if changed else "matched")
                    res.message = "; ".join(notes) or ("new investment" if out.action == "created" else "already in the master, unchanged")
                conn.execute("RELEASE import_row")
            except RowError as exc:
                conn.execute("ROLLBACK TO import_row")
                conn.execute("RELEASE import_row")
                res.status, res.message = "error", str(exc)
            except sqlite3.IntegrityError as exc:
                conn.execute("ROLLBACK TO import_row")
                conn.execute("RELEASE import_row")
                res.status = "error"
                res.message = ("that provider symbol is already mapped to a different investment"
                               if "provider_mapping" in str(exc) else f"database rejected the row: {exc}")
        if not dry_run:
            audit(conn, "import_master", "investment", filename, user_id,
                  {k: v for k, v in report.as_dict().items() if k != "rows"})
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK" if dry_run else "COMMIT")
    return report


# ------------------------------------------------------------------------------------------------ review queue
def list_review(conn: sqlite3.Connection, status: str = "open") -> list[dict]:
    out = []
    for q in conn.execute("SELECT * FROM import_review_queue WHERE status=? ORDER BY id", (status,)):
        cand = None
        if q["candidate_investment_id"]:
            c = conn.execute(
                """SELECT i.id, i.fs_name, i.type, i.currency, i.venue_mic, i.share_class, i.approved_status,
                          (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker,
                          (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='ISIN' AND d.valid_to IS NULL LIMIT 1) AS isin
                   FROM investment i WHERE i.id=?""", (q["candidate_investment_id"],)).fetchone()
            cand = dict(c) if c else None
        out.append({"id": q["id"], "source_file": q["source_file"], "row_number": q["row_number"], "row": json.loads(q["row_json"]),
                    "candidate": cand, "match_score": q["match_score"], "reason": q["reason"], "status": q["status"],
                    "created_at": q["created_at"]})
    return out
