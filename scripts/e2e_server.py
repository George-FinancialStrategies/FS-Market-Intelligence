"""Start a throwaway, seeded server (fixture provider, scheduler off) for browser tests.

Usage: python scripts/e2e_server.py [--port 4173]
Serves the API and the built frontend (apps/web/dist) from one origin.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import uvicorn
from app.config import Settings
from app.db.connection import open_db
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.ingestion import IngestionService
from app.services.seed import seed_universe


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=4173)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="fsmi-e2e-"))
    settings = Settings(db_path=tmp / "e2e.db", provider="fixture", scheduler_enabled=False, default_user="e2e")
    conn = open_db(settings.db_path)
    seed_universe(conn)
    provider = FixtureProvider()
    # Warm the cache the way the scheduler does at startup, so watchlists show prices and freshness.
    asyncio.run(IngestionService(conn, provider).refresh_due())
    app = create_app(settings, provider, conn)
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
