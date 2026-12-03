"""FastAPI application factory. Serves the JSON API (and the built frontend if present)."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.analytics.performance import minor_unit
from app.api import alerts as alerts_api
from app.api import approval as approval_api
from app.api import data_io as data_io_api
from app.api import funds as funds_api
from app.api import layouts as layouts_api
from app.api import serializers
from app.api import watchlists as watchlists_api
from app.api.deps import Context, ctx, current_user
from app.config import REPO_ROOT, Settings, get_settings, load_env_file
from app.db.connection import open_db
from app.jobs.scheduler import build_scheduler
from app.providers.base import MarketDataProvider, ProviderError
from app.providers.models import BarInterval
from app.providers.registry import get_provider
from app.services import bars as bars_svc
from app.services import indicators as ind_svc
from app.services import performance as perf_svc
from app.services.alerts import AlertService
from app.services.ingestion import IngestionService
from app.services.issues import open_issues
from app.services.links import tradingview_url
from app.services.notify import EmailNotifier


class CompareRequest(BaseModel):
    investment_ids: list[str] = Field(min_length=1, max_length=12)
    start: date | None = None
    end: date | None = None
    basis: str = "total"            # total | price
    currency: str = "local"         # local | NZD
    refresh: bool = True


def create_app(settings: Settings | None = None, provider: MarketDataProvider | None = None,
               conn=None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = conn or open_db(settings.db_path)
        prov = provider or get_provider(settings)
        ing = IngestionService(c, prov, buffer_minutes=settings.post_close_buffer_minutes)
        indicators = ind_svc.IndicatorService(c, clock=ing.clock, buffer_minutes=settings.post_close_buffer_minutes)
        alerts = AlertService(c, prov.name, clock=ing.clock, buffer_minutes=settings.post_close_buffer_minutes, ingestion=ing)
        caps = prov.capabilities()
        note = ("generated sample data, not market data" if prov.name == "fixture"
                else f"{prov.name}, licence class: {caps.licence_class.value}")
        notifier = EmailNotifier(c, settings, source_note=note, clock=ing.clock)
        app.state.ctx = Context(settings, c, prov, ing, indicators, alerts, notifier)
        sched = None
        if settings.scheduler_enabled:
            sched = build_scheduler(ing, settings.refresh_interval_minutes, alerts, notifier)
            sched.start()
        yield
        if sched:
            sched.shutdown(wait=False)

    app = FastAPI(title="FS Market Intelligence", version="0.1.0", lifespan=lifespan)
    app.include_router(data_io_api.router)          # before the generic /{id} routes: export.csv must not be read as an id
    app.include_router(watchlists_api.router)
    app.include_router(funds_api.router)
    app.include_router(approval_api.router)
    app.include_router(layouts_api.router)
    app.include_router(alerts_api.router)

    @app.get("/api/health")
    async def health(c: Context = Depends(ctx)):
        caps = c.provider.capabilities()
        return {"status": "ok", "provider": c.provider.name, "licence_class": caps.licence_class.value,
                "is_fixture": c.provider.name == "fixture"}

    @app.get("/api/investments")
    async def investments(q: str | None = None, type: str | None = None, approved: bool | None = None,
                          limit: int = Query(50, le=500), c: Context = Depends(ctx)):
        sql = [("SELECT i.*, (SELECT value FROM identifier d WHERE d.investment_id=i.id AND "
                "d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker "
                "FROM investment i WHERE i.active=1")]
        args: list = []
        if q:
            sql.append("AND (i.fs_name LIKE ? OR EXISTS (SELECT 1 FROM identifier d WHERE d.investment_id=i.id "
                       "AND d.valid_to IS NULL AND d.value LIKE ?))")
            args += [f"%{q}%", f"{q}%"]
        if type:
            sql.append("AND i.type=?")
            args.append(type.upper())
        if approved is not None:
            sql.append("AND i.approved_status=?")
            args.append("approved" if approved else "pending")
        sql.append("ORDER BY i.fs_name LIMIT ?")
        args.append(limit)
        return [dict(r) for r in c.conn.execute(" ".join(sql), args)]

    @app.get("/api/investments/{investment_id}")
    async def investment(investment_id: str, c: Context = Depends(ctx)):
        r = c.conn.execute("SELECT * FROM investment WHERE id=?", (investment_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "unknown investment")
        ids = [dict(i) for i in c.conn.execute(
            "SELECT scheme, provider, value, exchange, valid_from, valid_to, is_primary FROM identifier "
            "WHERE investment_id=? ORDER BY scheme, valid_from", (investment_id,))]
        ticker = next((i["value"] for i in ids if i["scheme"] == "TICKER" and not i["valid_to"]), None)
        return {**dict(r), "identifiers": ids, "issues": open_issues(c.conn, investment_id),
                "tradingview_url": tradingview_url(ticker, r["venue_mic"], r["type"])}

    @app.get("/api/investments/{investment_id}/bars")
    async def bars(investment_id: str, interval: BarInterval = BarInterval.D1,
                   start: date | None = None, end: date | None = None, refresh: bool = True,
                   c: Context = Depends(ctx)):
        try:
            bars_svc.venue_for(c.conn, investment_id)
        except LookupError:
            raise HTTPException(404, "unknown investment") from None
        end = end or date.today()
        start = start or end - timedelta(days=365 * 5)
        fetch = None
        if refresh:
            try:
                fetch = await c.ingestion.ensure_bars(investment_id, start, end)
            except ProviderError as exc:   # defensive: ensure_bars normally records failures itself
                raise HTTPException(502, f"provider error: {exc}") from None
        res = bars_svc.get_bars(c.conn, investment_id, interval, start, end, source=c.provider.name,
                                now=c.ingestion.clock(), buffer_minutes=c.settings.post_close_buffer_minutes)
        return serializers.bars_response(res, fetch)

    @app.get("/api/investments/{investment_id}/indicators")
    async def indicators(investment_id: str, ind: list[str] = Query(default=[]),
                         interval: BarInterval = BarInterval.D1, start: date | None = None,
                         end: date | None = None, refresh: bool = True, c: Context = Depends(ctx)):
        """Server-side indicators, e.g. ?ind=sma:50&ind=rsi:14&ind=macd:12,26,9&ind=bbands:20,2"""
        try:
            specs = [ind_svc.parse_spec(t) for t in (ind or ["sma:20", "rsi:14", "macd"])]
            if len({s.key for s in specs}) != len(specs):
                raise ind_svc.IndicatorSpecError("duplicate indicator in request")
            bars_svc.venue_for(c.conn, investment_id)
        except ind_svc.IndicatorSpecError as exc:
            raise HTTPException(422, str(exc)) from None
        except LookupError:
            raise HTTPException(404, "unknown investment") from None
        if refresh:
            await c.ingestion.ensure_bars(investment_id, date.today() - timedelta(days=365 * 5), date.today())
        return c.indicators.compute(investment_id, interval, specs, c.provider.name, start, end)

    async def _prepare(c: Context, ids: list[str], start: date, end: date, currency: str, refresh: bool):
        """Fetch any missing data (and FX for NZD views) before calculating."""
        types = {}
        for iid in ids:
            row = c.conn.execute("SELECT type FROM investment WHERE id=?", (iid,)).fetchone()
            if row is None:
                raise HTTPException(422, f"unknown investment {iid}")
            types[iid] = row["type"]
        if not refresh:
            return
        for iid in ids:
            if types[iid] not in ("FX", "FUND"):     # FX is not comparable; funds come from imports
                await c.ingestion.ensure_bars(iid, start, end)
        if currency == "NZD":
            ccys = {r["currency"] for r in c.conn.execute(
                f"SELECT currency FROM investment WHERE id IN ({','.join('?' * len(ids))})", ids)}
            for ccy in ccys - {"NZD"}:
                ccy = minor_unit(ccy)[0]
                fx = c.conn.execute(
                    "SELECT i.id FROM investment i JOIN identifier d ON d.investment_id=i.id WHERE i.type='FX' "
                    "AND d.scheme='TICKER' AND d.valid_to IS NULL AND d.value IN (?, ?)",
                    (f"NZD{ccy}", f"{ccy}NZD")).fetchone()
                if fx:
                    await c.ingestion.ensure_bars(fx["id"], start, end)

    @app.post("/api/compare")
    async def compare(req: CompareRequest, c: Context = Depends(ctx)):
        end = req.end or date.today()
        start = req.start or end - timedelta(days=365)
        await _prepare(c, req.investment_ids, start, end, req.currency, req.refresh)
        try:
            return perf_svc.compare(c.conn, req.investment_ids, start, end, source=c.provider.name,
                                    basis=req.basis, currency=req.currency, now=c.ingestion.clock(),
                                    buffer_minutes=c.settings.post_close_buffer_minutes)
        except perf_svc.CompareError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/api/investments/{investment_id}/metrics")
    async def metrics(investment_id: str, start: date | None = None, end: date | None = None,
                      currency: str = "local", refresh: bool = True, c: Context = Depends(ctx)):
        end = end or date.today()
        start = start or end - timedelta(days=365)
        await _prepare(c, [investment_id], start, end, currency, refresh)
        try:
            res = perf_svc.compare(c.conn, [investment_id], start, end, source=c.provider.name,
                                   currency=currency, now=c.ingestion.clock(),
                                   buffer_minutes=c.settings.post_close_buffer_minutes)
        except perf_svc.CompareError as exc:
            raise HTTPException(422, str(exc)) from None
        return {"window": res["window"], "metrics": res["table"][0], "meta": res["meta"][0],
                "warnings": res["warnings"]}

    @app.post("/api/admin/providers/{name}/refresh")
    async def refresh(name: str, investment_id: str | None = None, c: Context = Depends(ctx),
                      user: int = Depends(current_user)):
        if name != c.provider.name:
            raise HTTPException(404, f"provider {name!r} is not the active provider ({c.provider.name})")
        if investment_id:
            results = {investment_id: await c.ingestion.refresh_now(investment_id)}
            c.ingestion.evaluate_quality(investment_id)
        else:
            results = await c.ingestion.refresh_due()
        return {"provider": name, "results": {k: serializers.ingest_result(v) for k, v in results.items()}}

    @app.get("/api/data-quality/issues")
    async def issues(investment_id: str | None = None, c: Context = Depends(ctx)):
        return open_issues(c.conn, investment_id)

    dist = REPO_ROOT / "apps" / "web" / "dist"
    if dist.exists():   # production: serve the built UI from the same origin
        app.mount("/", StaticFiles(directory=Path(dist), html=True), name="web")
    return app


def asgi() -> FastAPI:
    """uvicorn --factory app.main:asgi (loads .env first; real environment variables win)."""
    load_env_file()
    return create_app()
