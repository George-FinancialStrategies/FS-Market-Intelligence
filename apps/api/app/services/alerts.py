"""Alert rules and events (in-app first).

Flow (research report, "Alert engine"):
  refresh only the instruments that have rules -> reject stale/invalid observations -> compute indicators
  -> evaluate rules -> dedupe by rule + bar -> persist the event.

Guarantees
  * A rule never fires from stale or missing data (unless that rule has allow_stale), nor from an invalid bar,
    an undefined indicator value, or a crossing that spans a missing session.
  * One event per (rule, bar): re-evaluating the same bar can never duplicate it.
  * A rule only looks at bars AFTER it was armed (created, edited or re-enabled), so a new rule never
    back-fires on history. Catch-up after downtime is exact but capped.
  * Every event stores the input bar's date AND the data source's own timestamp for that bar.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import numpy as np

from app.analytics import indicators as ind
from app.db.connection import transaction
from app.providers.models import BarInterval
from app.services import bars as bars_svc
from app.services import calendars
from app.services.alert_conditions import (
    Condition,
    ConditionError,
    compute_series,
    consecutive_checker,
    evaluate_bars,
    format_message,
    parse_condition,
)
from app.services.audit import audit
from app.services.indicators import load_frame

MAX_RULES_PER_USER = 100
MAX_CATCHUP_BARS = 10
PREVIEW_BARS = 60
_TS = "%Y-%m-%dT%H:%M:%SZ"

STATUS_LABELS = {
    "waiting": "Waiting for the next completed bar",
    "ok": "Active",
    "skipped_stale": "Paused: data is stale",
    "skipped_no_data": "Paused: no data stored",
    "disabled": "Switched off",
    "error": "Error: rule could not be evaluated",
}


class AlertError(ValueError):
    """Validation problem (HTTP 422)."""


class AlertNotFound(LookupError):
    """Unknown rule/event, or not owned by this user (HTTP 404)."""


@dataclass
class Summary:
    rules_checked: int = 0
    events_fired: int = 0
    statuses: Counter = field(default_factory=Counter)
    skipped_bars: Counter = field(default_factory=Counter)

    def as_dict(self) -> dict:
        return {"rules_checked": self.rules_checked, "events_fired": self.events_fired,
                "statuses": dict(self.statuses), "skipped_bars": dict(self.skipped_bars)}


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime(_TS)


class AlertService:
    def __init__(self, conn: sqlite3.Connection, source: str, *, engine: ind.IndicatorEngine | None = None, clock=None,
                 buffer_minutes: int = 45, ingestion=None, max_catchup: int = MAX_CATCHUP_BARS):
        self.conn = conn
        self.source = source
        self.engine = engine or ind.get_engine()
        self.clock = clock or (lambda: datetime.now(UTC))
        self.buffer = buffer_minutes
        self.ingestion = ingestion
        self.max_catchup = max_catchup

    # ------------------------------------------------------------------ helpers
    def _latest_bar(self, investment_id: str) -> str | None:
        r = self.conn.execute("SELECT MAX(timestamp) AS t FROM price_observation WHERE investment_id=? AND interval='1d' "
                              "AND source=?", (investment_id, self.source)).fetchone()
        return r["t"]

    def _armed_from(self, investment_id: str) -> str:
        return self._latest_bar(investment_id) or self.clock().date().isoformat()

    def _ticker(self, investment_id: str) -> str:
        r = self.conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='TICKER' AND valid_to IS NULL "
                              "LIMIT 1", (investment_id,)).fetchone()
        return r["value"] if r else investment_id[:8]

    def _own_rule(self, user_id: int, rule_id: int) -> sqlite3.Row:
        r = self.conn.execute("SELECT * FROM alert_rule WHERE id=? AND user_id=?", (rule_id, user_id)).fetchone()
        if r is None:
            raise AlertNotFound(f"alert {rule_id} not found")
        return r

    @staticmethod
    def _parse(condition: dict) -> Condition:
        try:
            return parse_condition(condition)
        except ConditionError as exc:
            raise AlertError(str(exc)) from None

    # ------------------------------------------------------------------ rules
    def create_rule(self, user_id: int, investment_id: str, condition: dict, *, name: str | None = None,
                    allow_stale: bool = False, enabled: bool = True) -> int:
        cond = self._parse(condition)
        inv = self.conn.execute("SELECT type, active FROM investment WHERE id=?", (investment_id,)).fetchone()
        if inv is None or not inv["active"]:
            raise AlertError(f"unknown investment {investment_id}")
        if inv["type"] in ("FUND", "FX"):
            raise AlertError("alerts need daily price bars: managed funds and FX pairs are not supported yet")
        if self.conn.execute("SELECT COUNT(*) FROM alert_rule WHERE user_id=?", (user_id,)).fetchone()[0] >= MAX_RULES_PER_USER:
            raise AlertError(f"you can have at most {MAX_RULES_PER_USER} alerts")
        name = (name or "").strip()[:80] or cond.describe()
        with transaction(self.conn):
            cur = self.conn.execute(
                "INSERT INTO alert_rule(user_id, investment_id, name, kind, condition_json, enabled, allow_stale, armed_from, "
                "last_status) VALUES (?,?,?,?,?,?,?,?, 'waiting')",
                (user_id, investment_id, name, cond.kind, json.dumps(cond.to_json()), int(enabled), int(allow_stale),
                 self._armed_from(investment_id)))
            audit(self.conn, "create", "alert_rule", cur.lastrowid, user_id, {"condition": cond.describe()})
        return int(cur.lastrowid)

    def update_rule(self, user_id: int, rule_id: int, *, name: str | None = None, condition: dict | None = None,
                    enabled: bool | None = None, allow_stale: bool | None = None) -> None:
        row = self._own_rule(user_id, rule_id)
        sets: dict[str, object] = {}
        rearm = False
        if condition is not None:
            cond = self._parse(condition)
            sets.update(condition_json=json.dumps(cond.to_json()), kind=cond.kind)
            rearm = True
        if name is not None:
            sets["name"] = name.strip()[:80] or None
        if allow_stale is not None:
            sets["allow_stale"] = int(allow_stale)
        if enabled is not None:
            sets["enabled"] = int(enabled)
            rearm = rearm or (enabled and not row["enabled"])         # re-enabling must not back-fire on the off period
            if not enabled:
                sets.update(last_status="disabled", last_status_detail=None)
        if rearm:
            sets.update(armed_from=self._armed_from(row["investment_id"]), last_evaluated_bar=None, last_status="waiting",
                        last_status_detail=None)
        if not sets:
            return
        cols = ", ".join(f"{k}=?" for k in sets)
        with transaction(self.conn):
            self.conn.execute(f"UPDATE alert_rule SET {cols} WHERE id=?", (*sets.values(), rule_id))
            audit(self.conn, "update", "alert_rule", rule_id, user_id, {k: v for k, v in sets.items() if k != "condition_json"})

    def delete_rule(self, user_id: int, rule_id: int) -> None:
        self._own_rule(user_id, rule_id)
        with transaction(self.conn):
            self.conn.execute("DELETE FROM alert_rule WHERE id=?", (rule_id,))
            audit(self.conn, "delete", "alert_rule", rule_id, user_id)

    def list_rules(self, user_id: int, investment_id: str | None = None) -> list[dict]:
        sql = ("SELECT r.*, i.fs_name FROM alert_rule r JOIN investment i ON i.id=r.investment_id WHERE r.user_id=?"
               + (" AND r.investment_id=?" if investment_id else "") + " ORDER BY r.id DESC")
        out = []
        for r in self.conn.execute(sql, (user_id, investment_id) if investment_id else (user_id,)):
            last = self.conn.execute("SELECT bar_timestamp, fired_at, message FROM alert_event WHERE rule_id=? "
                                     "ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
            try:
                cond = parse_condition(json.loads(r["condition_json"]))
                desc, cj = cond.describe(), cond.to_json()
            except (ConditionError, ValueError):
                desc, cj = "(unreadable rule)", None
            status = "disabled" if not r["enabled"] else r["last_status"]
            out.append({
                "id": r["id"], "investment_id": r["investment_id"], "ticker": self._ticker(r["investment_id"]),
                "investment_name": r["fs_name"], "name": r["name"] or desc, "description": desc, "kind": r["kind"],
                "condition": cj, "enabled": bool(r["enabled"]), "allow_stale": bool(r["allow_stale"]),
                "status": status, "status_label": STATUS_LABELS.get(status, status), "status_detail": r["last_status_detail"],
                "armed_from": r["armed_from"], "last_evaluated_bar": r["last_evaluated_bar"], "last_checked_at": r["last_checked_at"],
                "last_event": dict(last) if last else None, "created_at": r["created_at"],
            })
        return out

    # ------------------------------------------------------------------ events
    def list_events(self, user_id: int, *, unacknowledged: bool = False, limit: int = 100) -> list[dict]:
        sql = ("SELECT e.*, r.investment_id, r.name AS rule_name FROM alert_event e JOIN alert_rule r ON r.id=e.rule_id "
               "WHERE r.user_id=?" + (" AND e.acknowledged_at IS NULL" if unacknowledged else "")
               + " ORDER BY e.fired_at DESC, e.id DESC LIMIT ?")
        rows = self.conn.execute(sql, (user_id, limit)).fetchall()
        return [{"id": e["id"], "rule_id": e["rule_id"], "rule_name": e["rule_name"], "investment_id": e["investment_id"],
                 "ticker": self._ticker(e["investment_id"]), "bar_timestamp": e["bar_timestamp"],
                 "source_timestamp": e["source_timestamp"], "value": e["value"], "message": e["message"],
                 "fired_at": e["fired_at"], "acknowledged_at": e["acknowledged_at"]} for e in rows]

    def unacknowledged_count(self, user_id: int) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM alert_event e JOIN alert_rule r ON r.id=e.rule_id WHERE r.user_id=? "
                                 "AND e.acknowledged_at IS NULL", (user_id,)).fetchone()[0]

    def acknowledge(self, user_id: int, event_id: int) -> None:
        r = self.conn.execute("SELECT e.id FROM alert_event e JOIN alert_rule r ON r.id=e.rule_id WHERE e.id=? AND r.user_id=?",
                              (event_id, user_id)).fetchone()
        if r is None:
            raise AlertNotFound(f"event {event_id} not found")
        with transaction(self.conn):
            self.conn.execute("UPDATE alert_event SET acknowledged_at=COALESCE(acknowledged_at, ?) WHERE id=?",
                              (_ts(self.clock()), event_id))

    def acknowledge_all(self, user_id: int) -> int:
        with transaction(self.conn):
            cur = self.conn.execute(
                "UPDATE alert_event SET acknowledged_at=? WHERE acknowledged_at IS NULL AND rule_id IN "
                "(SELECT id FROM alert_rule WHERE user_id=?)", (_ts(self.clock()), user_id))
        return cur.rowcount

    # ------------------------------------------------------------------ evaluation
    async def evaluate_all(self) -> Summary:
        """Refresh only what rules need, then evaluate every enabled rule."""
        rules = self.conn.execute(
            "SELECT r.* FROM alert_rule r JOIN investment i ON i.id=r.investment_id WHERE r.enabled=1 AND i.active=1 "
            "ORDER BY r.investment_id, r.id").fetchall()
        by_inv: dict[str, list[sqlite3.Row]] = {}
        for r in rules:
            by_inv.setdefault(r["investment_id"], []).append(r)
        if self.ingestion is not None:
            start = self.clock().date() - timedelta(days=365 * 3)
            for inv in by_inv:
                await self.ingestion.ensure_bars(inv, start)     # no-op when up to date; honours provider backoff
        summary = Summary()
        for inv, rs in by_inv.items():
            self._evaluate_investment(inv, rs, summary)
        return summary

    def _set_status(self, rule_id: int, status: str, detail: str | None, now: datetime, evaluated_bar: str | None = None) -> None:
        if evaluated_bar is not None:
            self.conn.execute("UPDATE alert_rule SET last_status=?, last_status_detail=?, last_checked_at=?, "
                              "last_evaluated_bar=? WHERE id=?", (status, detail, _ts(now), evaluated_bar, rule_id))
        else:
            self.conn.execute("UPDATE alert_rule SET last_status=?, last_status_detail=?, last_checked_at=? WHERE id=?",
                              (status, detail, _ts(now), rule_id))

    def _evaluate_investment(self, investment_id: str, rules: list[sqlite3.Row], summary: Summary) -> None:
        now = self.clock()
        frame = load_frame(self.conn, investment_id, BarInterval.D1, self.source, now, self.buffer)
        fr = frame.freshness
        ticker = self._ticker(investment_id)
        cache: dict = {}

        def values(ref):
            if ref not in cache:
                cache[ref] = compute_series(ref, frame.o, frame.h, frame.lo, frame.c, frame.v, self.engine)
            return cache[ref]

        mic, _, _ = bars_svc.venue_for(self.conn, investment_id)
        sess_idx: dict = {}
        if frame.dates:
            sess_idx = {d: k for k, d in enumerate(calendars.sessions(mic, frame.dates[0], frame.dates[-1]))}
        consecutive = consecutive_checker(sess_idx, frame.dates)
        suspect = {r["timestamp"] for r in self.conn.execute(
            "SELECT timestamp FROM price_observation WHERE investment_id=? AND interval='1d' AND source=? AND quality_status<>'ok'",
            (investment_id, self.source))}
        iso = [d.isoformat() for d in frame.dates]
        valid = lambda i: iso[i] not in suspect and bool(np.isfinite(frame.c[i])) and frame.c[i] > 0

        with transaction(self.conn):
            for rule in rules:
                summary.rules_checked += 1
                if not frame.dates:
                    self._set_status(rule["id"], "skipped_no_data", "no bars stored", now)
                    summary.statuses["skipped_no_data"] += 1
                    continue
                if fr.is_stale and not rule["allow_stale"]:
                    self._set_status(rule["id"], "skipped_stale", fr.reason or "latest bar is behind the latest session", now)
                    summary.statuses["skipped_stale"] += 1
                    continue
                try:
                    cond = parse_condition(json.loads(rule["condition_json"]))
                    left = values(cond.left)
                    right = values(cond.right) if hasattr(cond.right, "name") else np.full(len(frame.dates), cond.right)
                except (ConditionError, ValueError) as exc:
                    self._set_status(rule["id"], "error", str(exc), now)
                    summary.statuses["error"] += 1
                    continue
                floor = max(rule["armed_from"] or "", rule["last_evaluated_bar"] or "")
                idxs = [i for i, d in enumerate(iso) if d > floor][-self.max_catchup:]
                if not idxs:
                    self._set_status(rule["id"], "ok" if rule["last_evaluated_bar"] else "waiting", None, now)
                    summary.statuses["ok" if rule["last_evaluated_bar"] else "waiting"] += 1
                    continue
                res = evaluate_bars(cond.op, left, right, idxs, consecutive, valid)
                for _, reason in res.skipped:
                    summary.skipped_bars[reason] += 1
                for hit in res.hits:
                    bar = iso[hit.index]
                    src = self.conn.execute("SELECT source_timestamp FROM price_observation WHERE investment_id=? AND "
                                            "interval='1d' AND source=? AND timestamp=?", (investment_id, self.source, bar)).fetchone()
                    cur = self.conn.execute(
                        "INSERT OR IGNORE INTO alert_event(rule_id, bar_timestamp, source_timestamp, value, message, fired_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (rule["id"], bar, src["source_timestamp"] if src else None, hit.left,
                         format_message(ticker, cond, hit, bar), _ts(now)))
                    summary.events_fired += cur.rowcount            # 0 when this rule+bar already fired: deduped
                detail = None
                if res.skipped:
                    detail = "; ".join(f"{iso[i]}: {why.replace('_', ' ')}" for i, why in res.skipped[-3:])
                self._set_status(rule["id"], "ok", detail, now, evaluated_bar=iso[idxs[-1]])
                summary.statuses["ok"] += 1

    # ------------------------------------------------------------------ preview
    def preview(self, investment_id: str, condition: dict, bars: int = PREVIEW_BARS) -> dict:
        """When WOULD this rule have fired over the last `bars` sessions? Nothing is stored."""
        cond = self._parse(condition)
        now = self.clock()
        frame = load_frame(self.conn, investment_id, BarInterval.D1, self.source, now, self.buffer)
        n = len(frame.dates)
        out = {"description": cond.describe(), "bars_considered": 0, "bars_evaluated": 0, "fires": [], "skipped": {},
               "last_bar": frame.dates[-1].isoformat() if frame.dates else None,
               "stale": frame.freshness.is_stale, "stale_reason": frame.freshness.reason}
        if n == 0:
            return out
        ticker = self._ticker(investment_id)
        left = compute_series(cond.left, frame.o, frame.h, frame.lo, frame.c, frame.v, self.engine)
        right = (compute_series(cond.right, frame.o, frame.h, frame.lo, frame.c, frame.v, self.engine)
                 if hasattr(cond.right, "name") else np.full(n, cond.right))
        mic, _, _ = bars_svc.venue_for(self.conn, investment_id)
        sess_idx = {d: k for k, d in enumerate(calendars.sessions(mic, frame.dates[0], frame.dates[-1]))}
        idxs = list(range(max(0, n - bars), n))
        res = evaluate_bars(cond.op, left, right, idxs, consecutive_checker(sess_idx, frame.dates),
                            lambda i: bool(np.isfinite(frame.c[i])) and frame.c[i] > 0)
        out.update(bars_considered=len(idxs), bars_evaluated=res.evaluated,
                   skipped=dict(Counter(why for _, why in res.skipped)),
                   fires=[{"bar": frame.dates[h.index].isoformat(), "value": h.left, "right": h.right,
                           "message": format_message(ticker, cond, h, frame.dates[h.index].isoformat())} for h in res.hits])
        return out

