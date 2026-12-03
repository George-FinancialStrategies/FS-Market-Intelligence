"""Watchlist and search routes."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import Context, User, ctx, current_user_info
from app.services import watchlists as wl

router = APIRouter(prefix="/api")
log = logging.getLogger("fsmi.watchlists")


class CreateWatchlist(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str = "personal"


class UpdateWatchlist(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    investment_ids: list[str] | None = Field(default=None, max_length=500)


class AddItem(BaseModel):
    investment_id: str


def _guard(fn):
    """Translate service errors into HTTP errors."""
    try:
        return fn()
    except wl.WatchlistNotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except wl.WatchlistForbidden as exc:
        raise HTTPException(403, str(exc)) from None
    except wl.WatchlistError as exc:
        raise HTTPException(422, str(exc)) from None


async def _fetch_new(c: Context, ids: list[str]) -> None:
    """Warm the cache for freshly added instruments without blocking the request."""
    end = date.today()
    for i in ids:
        try:
            await c.ingestion.ensure_bars(i, end - timedelta(days=365 * 2), end)
        except Exception:
            log.exception("warm-up fetch failed for %s", i)


@router.get("/search")
async def search(q: str = "", limit: int = Query(20, ge=1, le=50), c: Context = Depends(ctx)):
    return wl.search(c.conn, q, limit)


@router.get("/watchlists")
async def list_lists(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return wl.list_watchlists(c.conn, u.id)


@router.post("/watchlists", status_code=201)
async def create(body: CreateWatchlist, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    new_id = _guard(lambda: wl.create_watchlist(c.conn, u.id, body.name, body.kind,
                                                u.can_edit_approved_groups(c.settings)))
    return {"id": new_id}


@router.get("/watchlists/{watchlist_id}")
async def get_one(watchlist_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return _guard(lambda: wl.get_watchlist(c.conn, watchlist_id, u.id, c.provider.name, c.ingestion.clock(),
                                           c.settings.post_close_buffer_minutes))


@router.put("/watchlists/{watchlist_id}")
async def update(watchlist_id: int, body: UpdateWatchlist, tasks: BackgroundTasks,
                 u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    can = u.can_edit_approved_groups(c.settings)
    if body.name is not None:
        _guard(lambda: wl.rename_watchlist(c.conn, watchlist_id, u.id, body.name, can))
    if body.investment_ids is not None:
        added = _guard(lambda: wl.set_items(c.conn, watchlist_id, u.id, body.investment_ids, can))
        tasks.add_task(_fetch_new, c, added)
    return {"ok": True}


@router.delete("/watchlists/{watchlist_id}", status_code=204)
async def delete(watchlist_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: wl.delete_watchlist(c.conn, watchlist_id, u.id, u.can_edit_approved_groups(c.settings)))


@router.post("/watchlists/{watchlist_id}/items", status_code=201)
async def add_item(watchlist_id: int, body: AddItem, tasks: BackgroundTasks,
                   u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    added = _guard(lambda: wl.add_item(c.conn, watchlist_id, u.id, body.investment_id,
                                       u.can_edit_approved_groups(c.settings)))
    if added:
        tasks.add_task(_fetch_new, c, [body.investment_id])
    return {"added": added}


@router.delete("/watchlists/{watchlist_id}/items/{investment_id}", status_code=204)
async def remove_item(watchlist_id: int, investment_id: str, u: User = Depends(current_user_info),
                      c: Context = Depends(ctx)):
    _guard(lambda: wl.remove_item(c.conn, watchlist_id, u.id, investment_id,
                                  u.can_edit_approved_groups(c.settings)))


@router.post("/watchlists/{watchlist_id}/refresh")
async def refresh(watchlist_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    """Manual refresh of every instrument in the list (honours provider backoff)."""
    _guard(lambda: wl.get_watchlist(c.conn, watchlist_id, u.id, c.provider.name, c.ingestion.clock()))
    ids = wl.item_ids(c.conn, watchlist_id)
    results = await asyncio.gather(*(c.ingestion.refresh_now(i) for i in ids))
    for i in ids:
        c.ingestion.evaluate_quality(i)
    return {"refreshed": {i: r.status for i, r in zip(ids, results, strict=True)}}
