"""Start a throwaway, seeded server (fixture provider, scheduler off) for browser tests.

Usage: python scripts/e2e_server.py [--port 4173]
Serves the API and the built frontend (apps/web/dist) from one origin.

Seeds the 19-instrument universe, warms the price cache, and creates one alert for user "e2e" that has
genuinely fired: the rule is armed from a few sessions back, then the clock moves forward and the real
evaluation engine runs, so the browser tests see real events with real bar and source timestamps.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import uvicorn
from app.config import Settings
from app.db.connection import open_db
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.alerts import AlertService
from app.services.audit import get_or_create_user
from app.services.ingestion import IngestionService
from app.services.investments import ImportRow, create_investment
from app.services.seed import seed_universe


async def _seed_fired_alert(conn) -> None:
    now = datetime.now(UTC)
    earlier = now - timedelta(days=8)
    provider = FixtureProvider(now=earlier)
    ing = IngestionService(conn, provider, clock=lambda: earlier)
    await ing.refresh_due()                                          # prices as they were 8 days ago
    user = get_or_create_user(conn, "e2e")
    fph = conn.execute("SELECT i.id FROM investment i JOIN identifier d ON d.investment_id=i.id AND d.scheme='TICKER' "
                       "WHERE d.value='FPH'").fetchone()["id"]
    alerts = AlertService(conn, "fixture", clock=lambda: earlier)
    alerts.create_rule(user, fph, {"left": {"series": "close"}, "op": "is_above", "right": {"value": 0.01}},
                       name="FPH close above 0.01 (seeded)")        # armed from the bar 8 days ago; true on every bar
    provider._now = now                                              # the clock moves on...
    ing.clock = lambda: now
    alerts.clock = lambda: now
    alerts.ingestion = ing
    await ing.refresh_due()
    await alerts.evaluate_all()                                      # ...and the engine fires for each completed bar since


def seed_fired_alert(conn) -> None:
    asyncio.run(_seed_fired_alert(conn))                             # one event loop for the whole seeding


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=4173)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="fsmi-e2e-"))
    settings = Settings(db_path=tmp / "e2e.db", provider="fixture", scheduler_enabled=False, default_user="e2e")
    conn = open_db(settings.db_path)
    seed_universe(conn)
    # A managed fund with no NAVs yet, so the browser tests can import unit prices for it.
    create_investment(conn, ImportRow("Harbour NZ Index Shares Fund", "FUND", "NZD", "HNZI", manager="Harbour"), approved_status="approved")
    # A pending investment, so the browser tests can approve it.
    create_investment(conn, ImportRow("Approval Test Holdings", "SHARE", "NZD", "APPR", "XNZE"))
    seed_fired_alert(conn)
    provider = FixtureProvider()
    # Warm the cache the way the scheduler does at startup, so watchlists show prices and freshness.
    asyncio.run(IngestionService(conn, provider).refresh_due())
    app = create_app(settings, provider, conn)
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
