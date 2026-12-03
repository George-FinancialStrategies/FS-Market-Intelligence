"""Go-live gate for a real market-data provider.

The app runs on fixture data until rights are confirmed. This module turns "are we allowed and ready?" into explicit checks so the
answer is not a feeling:

  rights     the provider has a row in docs/data-licensing/RIGHTS_MATRIX.md with the questions that decide business use answered,
             a decision recorded, and a link to the written reply
  licence    FS_<PROVIDER>_LICENCE_CLASS is not "unconfirmed" and says what the written reply allows
  enabled    the adapter's enable flag is on
  key        an API key can be found (its value is never printed)
  mappings   every approved, active investment has a confirmed mapping to the provider's symbols

It reads files and the database only; it never calls the provider. Run `check_coverage.py` and `reconcile.py` for the data itself.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"

# The matrix columns that decide whether business use is allowed at all (question numbers from VENDOR_QUESTIONS.md).
REQUIRED_QUESTIONS = {
    1: "professional/commercial class",
    4: "central cache",
    6: "derived data storable",
    7: "internal browser display",
}
REQUIRED_PLAIN = ("Date answered", "Decision", "Written reply link")


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def read_matrix(path: Path) -> list[dict[str, str]]:
    """Parse the markdown table into one dict per provider row (header text -> cell)."""
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("|")]
    if len(lines) < 3:
        return []
    header = _cells(lines[0])
    rows = []
    for ln in lines[2:]:                                  # lines[1] is the |---| separator
        cells = _cells(ln)
        cells += [""] * (len(header) - len(cells))
        rows.append(dict(zip(header, cells, strict=False)))
    return rows


def _find_row(rows: list[dict[str, str]], provider: str) -> dict[str, str] | None:
    for r in rows:
        first = next(iter(r.values()), "")
        if first.lower().startswith(provider.lower()):
            return r
    return None


def check_rights(matrix: Path, provider: str) -> Check:
    if not matrix.is_file():
        return Check("rights", FAIL, f"{matrix} not found")
    row = _find_row(read_matrix(matrix), provider)
    if row is None:
        return Check("rights", FAIL, f"no row for '{provider}' in RIGHTS_MATRIX.md: add one and send the questions in VENDOR_QUESTIONS.md")
    missing = []
    for col, value in row.items():
        q = re.search(r"\(Q(\d+)\)", col)
        if q and int(q.group(1)) in REQUIRED_QUESTIONS and not value:
            missing.append(f"Q{q.group(1)} {REQUIRED_QUESTIONS[int(q.group(1))]}")
        elif col in REQUIRED_PLAIN and not value:
            missing.append(col)
    if missing:
        return Check("rights", FAIL, "not answered in writing yet: " + ", ".join(missing))
    decision = row.get("Decision", "")
    if re.match(r"\s*(no|reject|declin|not allowed|do not)", decision, re.IGNORECASE):
        return Check("rights", FAIL, f"the recorded decision is '{decision}'")
    return Check("rights", PASS, f"answered in writing; decision: {decision}")


def check_licence(licence_class: str) -> Check:
    if licence_class.lower() == "unconfirmed":
        return Check("licence", FAIL, "licence class is 'unconfirmed': set it to what the written reply allows (personal or commercial)")
    if licence_class.lower() == "personal":
        return Check("licence", WARN, "licence class is 'personal': a personal plan is normally not for business or multi-adviser use")
    return Check("licence", PASS, f"licence class is '{licence_class}'")


def check_enabled(enabled: bool, flag: str) -> Check:
    return Check("enabled", PASS if enabled else FAIL, f"{flag} is {'on' if enabled else 'off'}" + ("" if enabled else ": the adapter stays disabled until it is true"))


def check_key(has_key: bool, name: str) -> Check:
    return Check("key", PASS if has_key else FAIL,
                 f"{name} found" if has_key else f"no {name}: store it with 'python -m app.secrets set {name}' (or set FS_{name} / FS_{name}_FILE)")


def check_mappings(conn: sqlite3.Connection, provider: str, limit: int = 12) -> Check:
    rows = conn.execute(
        """SELECT i.fs_name,
                  (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker
           FROM investment i
           WHERE i.approved_status='approved' AND i.active=1
             AND NOT EXISTS (SELECT 1 FROM provider_mapping m WHERE m.investment_id=i.id AND m.provider=? AND m.status='confirmed')
             AND i.type <> 'FUND'                       -- managed funds come from manager files, not a price feed
           ORDER BY i.fs_name""", (provider,)).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM investment WHERE approved_status='approved' AND active=1 AND type <> 'FUND'").fetchone()[0]
    if total == 0:
        return Check("mappings", WARN, "no approved, active investments yet")
    if rows:
        names = ", ".join(f"{r['ticker'] or r['fs_name']}" for r in rows[:limit]) + (" …" if len(rows) > limit else "")
        return Check("mappings", FAIL, f"{len(rows)} of {total} approved investments have no confirmed {provider} mapping: {names}. "
                                       f"Import a map_{provider} column in the Data tab")
    return Check("mappings", PASS, f"all {total} approved investments are mapped to {provider}")


def overall(checks: list[Check]) -> str:
    if any(c.status == FAIL for c in checks):
        return FAIL
    return WARN if any(c.status == WARN for c in checks) else PASS


def render(provider: str, checks: list[Check]) -> str:
    width = max(len(c.name) for c in checks)
    lines = [f"Go-live check for provider: {provider}", ""]
    lines += [f"  {c.status:<4}  {c.name:<{width}}  {c.detail}" for c in checks]
    verdict = overall(checks)
    lines += ["", {PASS: "READY: all checks passed. Now run check_coverage.py and reconcile.py against the live data.",
                   WARN: "READY WITH WARNINGS: read each WARN before relying on it.",
                   FAIL: "NOT READY: fix every FAIL before using this provider for business."}[verdict]]
    return "\n".join(lines)
