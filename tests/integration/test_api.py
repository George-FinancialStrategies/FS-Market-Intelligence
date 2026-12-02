from datetime import date

import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    conn = connect(":memory:")
    migrate(conn)
    inv = create_investment(conn, ImportRow("Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE"),
                            approved_status="approved")
    set_provider_mapping(conn, inv, "fixture", "FPH.NZ")
    app = create_app(Settings(scheduler_enabled=False, default_user="tester"), FixtureProvider(), conn)
    with TestClient(app) as c:
        c.inv = inv
        yield c


def test_health_says_fixture(client):
    j = client.get("/api/health").json()
    assert j["provider"] == "fixture" and j["is_fixture"] and j["licence_class"] == "fixture"


def test_search_investments(client):
    r = client.get("/api/investments", params={"q": "FPH"}).json()
    assert len(r) == 1 and r[0]["ticker"] == "FPH"
    assert client.get("/api/investments", params={"q": "zzz"}).json() == []


def test_bars_carry_provenance_freshness_and_fetch_info(client):
    end = date.today().isoformat()
    j = client.get(f"/api/investments/{client.inv}/bars", params={"end": end}).json()
    assert j["bars"] and j["interval"] == "1d" and j["fetch"]["status"] == "fetched"
    p = j["provenance"]
    assert {"source", "retrieved_at", "source_timestamp", "licence_class", "is_adjusted",
            "is_delayed", "quality_flags"} <= set(p)
    assert p["licence_class"] == "fixture" and "fixture_data" in p["quality_flags"]
    assert j["freshness"]["status"] == "fresh" and j["gaps"] == []
    again = client.get(f"/api/investments/{client.inv}/bars", params={"end": end}).json()
    assert again["fetch"]["status"] == "up_to_date"


def test_monthly_interval_is_derived(client):
    j = client.get(f"/api/investments/{client.inv}/bars", params={"interval": "1mo"}).json()
    assert j["bars"] and "derived" in j["provenance"]["quality_flags"]


def test_manual_refresh_and_issues(client):
    r = client.post("/api/admin/providers/fixture/refresh").json()
    assert r["results"][client.inv]["status"] == "fetched"
    assert client.post("/api/admin/providers/eodhd/refresh").status_code == 404
    assert client.get("/api/data-quality/issues").json() == []


def test_unknown_investment_404(client):
    assert client.get("/api/investments/nope/bars").status_code == 404
