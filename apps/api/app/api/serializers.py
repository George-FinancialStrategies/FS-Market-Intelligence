from __future__ import annotations

from app.services.bars import BarsResult
from app.services.ingestion import IngestResult


def bars_response(res: BarsResult, fetch: IngestResult | None) -> dict:
    f = res.freshness
    return {
        "investment_id": res.investment_id,
        "interval": res.interval.value,
        "currency": res.currency,
        "bars": [{"time": b.date.isoformat(), "open": b.open, "high": b.high, "low": b.low,
                  "close": b.close, "adjusted_close": b.adjusted_close, "volume": b.volume,
                  "quality_flags": list(b.quality_flags)} for b in res.bars],
        "provenance": res.provenance,
        "freshness": {"status": f.status, "is_stale": f.is_stale, "last_bar_date": _d(f.last_bar_date),
                      "expected_last_session": _d(f.expected_last_session), "lag_sessions": f.lag_sessions,
                      "last_success_at": f.last_success_at, "fetch_failing": f.fetch_failing,
                      "backoff_until": f.backoff_until, "reason": f.reason},
        "gaps": [d.isoformat() for d in res.gaps],
        "fetch": ingest_result(fetch) if fetch else None,
    }


def ingest_result(r: IngestResult) -> dict:
    return {"status": r.status, "bars_written": r.bars_written, "actions_written": r.actions_written,
            "ranges": [[a.isoformat(), b.isoformat()] for a, b in r.ranges], "error": r.error,
            "backoff_until": r.backoff_until}


def _d(d):
    return d.isoformat() if d else None
