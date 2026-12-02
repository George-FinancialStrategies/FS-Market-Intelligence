"""Saved layout routes (per user)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import Context, User, ctx, current_user_info
from app.services import layouts as svc

router = APIRouter(prefix="/api/layouts")


class PanelIn(BaseModel):
    slot: int
    investment_id: str | None = None
    timeframe: str = "1d"
    indicators: list[str] = Field(default_factory=list, max_length=svc.MAX_INDICATORS)
    options: dict[str, str] = Field(default_factory=dict, max_length=4)


class LayoutIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    panel_count: int
    link_symbol: bool = True
    link_timeframe: bool = False
    link_crosshair: bool = True
    panels: list[PanelIn] = Field(default_factory=list, max_length=4)


def _guard(fn):
    try:
        return fn()
    except svc.LayoutNotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except svc.LayoutError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
async def list_all(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return svc.list_layouts(c.conn, u.id)


@router.get("/{layout_id}")
async def get_one(layout_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return _guard(lambda: svc.get_layout(c.conn, layout_id, u.id))


@router.post("", status_code=201)
async def create(body: LayoutIn, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return {"id": _guard(lambda: svc.save_layout(c.conn, u.id, body.model_dump()))}


@router.put("/{layout_id}")
async def replace(layout_id: int, body: LayoutIn, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: svc.save_layout(c.conn, u.id, body.model_dump(), layout_id))
    return {"id": layout_id}


@router.delete("/{layout_id}", status_code=204)
async def delete(layout_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: svc.delete_layout(c.conn, layout_id, u.id))
