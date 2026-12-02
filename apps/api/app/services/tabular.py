"""Reading and writing uploaded/downloaded tables (CSV, TSV, semicolon-CSV, XLSX). Pure: no database.

Safety
  * Size and row limits, so a stray huge file cannot exhaust memory.
  * Spreadsheet formula injection: on export any text cell that starts with = + - @ (or a tab/CR) is
    prefixed with an apostrophe, so Excel shows it as text instead of running it. On import the same
    apostrophe is removed again, so exports round-trip unchanged.
  * Excel in New Zealand often saves CSV as Windows-1252 (macrons in te reo names): UTF-8 is tried first,
    then Windows-1252. Exports are UTF-8 with a BOM so Excel opens them correctly.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path

MAX_BYTES = 2_000_000
MAX_ROWS = 5000
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


class TableError(ValueError):
    """The file cannot be read as a table (HTTP 422, or 413 for size)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def safe_cell(value: object) -> str:
    s = "" if value is None else str(value)
    return "'" + s if s.startswith(_FORMULA_START) else s


def unsafe_strip(value: str) -> str:
    """Undo safe_cell: a leading apostrophe before a formula character was added on export."""
    return value[1:] if len(value) > 1 and value[0] == "'" and value[1] in "=+-@" else value


def write_csv(columns: Sequence[str], rows: Iterable[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([safe_cell(r.get(c)) for c in columns])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _delimiter(text: str) -> str:
    first = text.lstrip("\r\n").split("\n", 1)[0]
    counts = {d: first.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return unsafe_strip(str(v).strip())


def read_table(filename: str, content: bytes, aliases: dict[str, str] | None = None
               ) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Return (headers, [(line_number, row)]). Headers are lower-cased; blank rows are dropped."""
    if len(content) > MAX_BYTES:
        raise TableError(f"file is larger than {MAX_BYTES // 1_000_000} MB", 413)
    if not content.strip():
        raise TableError("the file is empty")
    suffix = Path(filename).suffix.lower()
    aliases = aliases or {}
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        try:
            ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 - openpyxl raises many types for corrupt files
            raise TableError(f"could not read the spreadsheet: {type(exc).__name__}") from None
        raw = [[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
    elif suffix in (".csv", ".tsv", ".txt", ""):
        text = _decode(content)
        raw = [[_cell(c) for c in r] for r in csv.reader(io.StringIO(text), delimiter=_delimiter(text))]
    else:
        raise TableError("unsupported file type: use .csv or .xlsx")
    if not raw:
        raise TableError("the file is empty")
    headers = [aliases.get(h.strip().lower(), h.strip().lower()) for h in raw[0]]
    if not any(headers):
        raise TableError("the first row must be a header row")
    rows: list[tuple[int, dict[str, str]]] = []
    for n, r in enumerate(raw[1:], start=2):
        if not any(c.strip() for c in r):
            continue
        rows.append((n, {h: (r[i] if i < len(r) else "") for i, h in enumerate(headers) if h}))
        if len(rows) > MAX_ROWS:
            raise TableError(f"more than {MAX_ROWS} rows: split the file")
    return [h for h in headers if h], rows
