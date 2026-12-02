"""Approval routes: list investments by status, approve/reject/deactivate (approval editors only).

All handlers are async def (the shared SQLite connection must only be used on the event loop thread).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import Context, User, ctx, current_user_info
from app.services import approval

router = APIRouter(prefix="/api")


class ApprovalChange(BaseModel):
    status: str | None = None      # approved | pending | rejected
    active: bool | None = None


@router.get("/approvals")
async def list_approvals(status: str | None = Query(None), q: str | None = Query(None, max_length=100),
                         u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    try:
        out = approval.list_investments(c.conn, status=status or None, q=q)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"can_edit": u.can_edit_approved_groups(c.settings), **out}


@router.post("/approvals/{investment_id}")
async def change_approval(investment_id: str, body: ApprovalChange, u: User = Depends(current_user_info),
                          c: Context = Depends(ctx)):
    if not u.can_edit_approved_groups(c.settings):
        raise HTTPException(403, "only an approval editor may approve, reject or deactivate investments")
    try:
        c.conn.execute("BEGIN IMMEDIATE")
        try:
            out = approval.set_approval(c.conn, investment_id, status=body.status, active=body.active, user_id=u.id)
            c.conn.execute("COMMIT")
        except BaseException:
            c.conn.execute("ROLLBACK")
            raise
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return out
