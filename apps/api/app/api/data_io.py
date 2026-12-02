"""Import/export routes: investment master, watchlists and the import review queue.

All handlers are async def (the shared SQLite connection must only be used on the event loop thread).
"""
from __future__ import annotations

import re
from datetime import date

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from pydantic import BaseModel

from app.api.deps import Context, User, ctx, current_user_info
from app.api.watchlists import _fetch_new, _guard
from app.services import investments as inv_svc
from app.services import master_io, watchlist_io
from app.services.tabular import MAX_BYTES, TableError

router = APIRouter(prefix="/api")


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"file is larger than {MAX_BYTES // 1_000_000} MB")
    return data


def _csv(content: bytes, stem: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-") or "export"
    return Response(content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe}-{date.today().isoformat()}.csv"'})


def _table_guard(fn):
    try:
        return fn()
    except TableError as exc:
        raise HTTPException(exc.status, str(exc)) from None


# ------------------------------------------------------------------------------------------ investment master
@router.get("/investments/export.csv")
async def export_master(status: str = Query("all", pattern="^(all|approved)$"), c: Context = Depends(ctx)):
    return _csv(master_io.export_master(c.conn, status), f"fs-investments-{status}")


@router.post("/investments/import")
async def import_master(file: UploadFile = File(...), dry_run: bool = Form(False), u: User = Depends(current_user_info),
                        c: Context = Depends(ctx)):
    data = await _read(file)
    report = _table_guard(lambda: master_io.import_master(c.conn, file.filename or "upload.csv", data, user_id=u.id,
                                                          can_approve=u.can_edit_approved_groups(c.settings), dry_run=dry_run))
    return {**report.as_dict(), "can_approve": u.can_edit_approved_groups(c.settings)}


# ------------------------------------------------------------------------------------------ review queue
class Resolve(BaseModel):
    decision: str       # merge | create | reject


@router.get("/review-queue")
async def review_queue(status: str = Query("open", pattern="^(open|merged|created|rejected)$"), u: User = Depends(current_user_info),
                       c: Context = Depends(ctx)):
    return {"can_resolve": u.can_edit_approved_groups(c.settings), "items": master_io.list_review(c.conn, status)}


@router.post("/review-queue/{review_id}/resolve")
async def resolve_review(review_id: int, body: Resolve, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    """A person decides: merge into the candidate, create a separate investment, or reject the row."""
    if not u.can_edit_approved_groups(c.settings):
        raise HTTPException(403, "only an approval editor may resolve import reviews")
    try:
        inv_id = inv_svc.resolve_review(c.conn, review_id, body.decision, u.id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"id": review_id, "decision": body.decision, "investment_id": inv_id}


# ------------------------------------------------------------------------------------------ watchlists
@router.get("/watchlists/{watchlist_id}/export.csv")
async def export_watchlist(watchlist_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    name, data = _guard(lambda: watchlist_io.export_watchlist(c.conn, watchlist_id, u.id))
    return _csv(data, f"fs-watchlist-{name}")


@router.post("/watchlists/import")
async def import_watchlist(tasks: BackgroundTasks, file: UploadFile = File(...), watchlist_id: int | None = Form(None),
                           new_name: str | None = Form(None), mode: str = Form("append"), dry_run: bool = Form(False),
                           split_sections: bool = Form(False), u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    data = await _read(file)

    def run():
        return _table_guard(lambda: watchlist_io.import_watchlist(
            c.conn, file.filename or "upload.csv", data, user_id=u.id, can_edit_groups=u.can_edit_approved_groups(c.settings),
            watchlist_id=watchlist_id, new_name=new_name, mode=mode, dry_run=dry_run, split_sections=split_sections))

    report, new_ids = _guard(run)
    if new_ids:
        tasks.add_task(_fetch_new, c, list(dict.fromkeys(new_ids)))      # warm prices for what was just added
    return report.as_dict()

