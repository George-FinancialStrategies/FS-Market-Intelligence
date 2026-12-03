"""Alert routes (per user). Every handler is async def: the shared SQLite connection is only used on the event loop."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import Context, User, ctx, current_user_info
from app.services.alerts import AlertError, AlertNotFound
from app.services.notify import NotifyError

router = APIRouter(prefix="/api/alerts")


class RuleIn(BaseModel):
    investment_id: str
    condition: dict
    name: str | None = Field(default=None, max_length=80)
    allow_stale: bool = False
    enabled: bool = True
    timeframe: str = Field(default="D", pattern="^[DW]$")


class RulePatch(BaseModel):
    condition: dict | None = None
    name: str | None = Field(default=None, max_length=80)
    allow_stale: bool | None = None
    enabled: bool | None = None


class PreviewIn(BaseModel):
    investment_id: str
    condition: dict
    bars: int = Field(default=60, ge=5, le=250)
    timeframe: str = Field(default="D", pattern="^[DW]$")


def _guard(fn):
    try:
        return fn()
    except AlertNotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except AlertError as exc:
        raise HTTPException(422, str(exc)) from None


# NOTE: fixed paths such as /notifications must be declared before the /{rule_id} routes.
class NotificationPrefs(BaseModel):
    email: str | None = Field(default=None, max_length=254)
    email_enabled: bool = False


@router.get("/notifications")
async def get_notifications(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    """Delivery settings for this user. The SMTP host, user and password are never returned."""
    return c.notifier.get_prefs(u.id)


@router.put("/notifications")
async def set_notifications(body: NotificationPrefs, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    try:
        return c.notifier.set_prefs(u.id, email=body.email, enabled=body.email_enabled)
    except NotifyError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/notifications/test")
async def test_notification(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    try:
        await c.notifier.send_test(u.id)
    except NotifyError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"sent": True}


@router.get("")
async def list_rules(investment_id: str | None = None, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return c.alerts.list_rules(u.id, investment_id)


@router.post("", status_code=201)
async def create_rule(body: RuleIn, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    rid = _guard(lambda: c.alerts.create_rule(u.id, body.investment_id, body.condition, name=body.name,
                                              allow_stale=body.allow_stale, enabled=body.enabled, timeframe=body.timeframe))
    return {"id": rid}


@router.put("/{rule_id}")
async def update_rule(rule_id: int, body: RulePatch, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: c.alerts.update_rule(u.id, rule_id, name=body.name, condition=body.condition, enabled=body.enabled,
                                        allow_stale=body.allow_stale))
    return {"id": rule_id}


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(rule_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: c.alerts.delete_rule(u.id, rule_id))


@router.post("/preview")
async def preview(body: PreviewIn, c: Context = Depends(ctx)):
    """When would this rule have fired recently? Nothing is stored and no event is created."""
    from app.services import bars as bars_svc

    try:
        bars_svc.venue_for(c.conn, body.investment_id)
    except LookupError:
        raise HTTPException(404, "unknown investment") from None
    return _guard(lambda: c.alerts.preview(body.investment_id, body.condition, body.bars, body.timeframe))


@router.get("/events")
async def list_events(unacknowledged: bool = False, limit: int = Query(100, ge=1, le=500),
                      u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return {"unacknowledged": c.alerts.unacknowledged_count(u.id),
            "events": c.alerts.list_events(u.id, unacknowledged=unacknowledged, limit=limit)}


@router.post("/events/ack-all")
async def ack_all(u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    return {"acknowledged": c.alerts.acknowledge_all(u.id)}


@router.post("/events/{event_id}/ack")
async def ack(event_id: int, u: User = Depends(current_user_info), c: Context = Depends(ctx)):
    _guard(lambda: c.alerts.acknowledge(u.id, event_id))
    return {"id": event_id}


@router.post("/evaluate")
async def evaluate_now(c: Context = Depends(ctx), _: User = Depends(current_user_info)):
    """Check every enabled rule now (also runs on each scheduler tick)."""
    return (await c.alerts.evaluate_all()).as_dict()
