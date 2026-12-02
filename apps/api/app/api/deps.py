"""Shared request context and identity for API routers."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request

from app.config import Settings
from app.providers.base import MarketDataProvider
from app.services import indicators as ind_svc
from app.services.audit import get_or_create_user
from app.services.ingestion import IngestionService


@dataclass
class Context:
    settings: Settings
    conn: object
    provider: MarketDataProvider
    ingestion: IngestionService
    indicators: ind_svc.IndicatorService


@dataclass(frozen=True)
class User:
    id: int
    name: str

    def can_edit_approved_groups(self, settings: Settings) -> bool:
        editors = settings.group_editors
        return not editors or self.name.lower() in editors


def ctx(request: Request) -> Context:
    return request.app.state.ctx


def current_user_info(request: Request, c: Context = Depends(ctx)) -> User:
    # Local/office-trusted deployment: identity comes from a header set by the reverse proxy,
    # falling back to the Windows user running the server. This is not authentication.
    name = (request.headers.get("x-fs-user") or c.settings.default_user).strip()
    return User(get_or_create_user(c.conn, name), name)


def current_user(u: User = Depends(current_user_info)) -> int:
    return u.id
