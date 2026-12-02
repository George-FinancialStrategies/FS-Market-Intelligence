"""Managed-fund routes: NAV import with provenance, history, and per-fund stale thresholds.

NAVs come from files supplied by the manager or an adviser data file; nothing is scraped. Changing shared fund data
(importing NAVs, setting a stale threshold) is limited to approval editors, like the investment master.
All handlers are async def (the shared SQLite connection must only be used on the event loop thread).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.data_io import _read, _table_guard
from app.api.deps import Context, User, ctx, current_user_info
from app.services import funds as svc

router = APIRouter(prefix="/api/funds")


class PolicyIn(BaseModel):
    expected_cadence: str = Field(pattern="^(daily|weekly|monthly|quarterly)$")
    stale_after_days: int | None = Field(default=None, ge=1, le=400)


def _fund_or_404(c: Context, fund_id: str) -> dict:
    r = c.conn.execute("SELECT id, fs_name, type FROM investment WHERE id=? AND active=1", (fund_id,)).fetchone()
    if r is None or r["type"] != "FUND":
        raise HTTPException(404, "unknown managed fund")
    return dict(r)


@router.get("")
async def list_funds(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return {"can_edit": u.can_edit_approved_groups(c.settings), "default_stale_days": svc.CADENCE_STALE_DAYS,
            "funds": svc.list_funds(c.conn)}


@router.get("/{fund_id}/nav")
async def nav(fund_id: str, limit: int = Query(250, ge=1, le=2000), c: Context = Depends(ctx)):
    f = _fund_or_404(c, fund_id)
    return {"fund": f["fs_name"], "navs": svc.nav_history(c.conn, fund_id, limit)}


@router.post("/import")
async def import_navs(file: UploadFile = File(...), default_source: str | None = Form(None), default_document: str | None = Form(None),
                      dry_run: bool = Form(False), u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    if not u.can_edit_approved_groups(c.settings):
        raise HTTPException(403, "only an approval editor may import fund NAVs")
    data = await _read(file)
    rep = _table_guard(lambda: svc.import_navs(c.conn, file.filename or "upload.csv", data, user_id=u.id,
                                               default_source=default_source, default_document=default_document or file.filename,
                                               dry_run=dry_run))
    return rep.as_dict()


@router.put("/{fund_id}/policy")
async def set_policy(fund_id: str, body: PolicyIn, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    if not u.can_edit_approved_groups(c.settings):
        raise HTTPException(403, "only an approval editor may change a fund's stale threshold")
    _fund_or_404(c, fund_id)
    svc.set_fund_policy(c.conn, fund_id, body.expected_cadence, body.stale_after_days)
    return {"id": fund_id, **svc.fund_freshness(c.conn, fund_id)}
