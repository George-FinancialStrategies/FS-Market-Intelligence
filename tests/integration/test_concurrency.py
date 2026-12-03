"""Guards the single-connection invariant: all DB work happens on the event-loop thread."""
import asyncio
import inspect
import threading

import httpx
from app.api import deps
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from fastapi.routing import APIRoute


def test_every_database_touching_dependency_and_handler_is_async():
    """A plain `def` dependency runs in FastAPI's thread pool and would share the connection across threads."""
    for fn in (deps.ctx, deps.current_user_info, deps.current_user):
        assert inspect.iscoroutinefunction(fn), fn.__name__
    app = create_app(Settings(scheduler_enabled=False), FixtureProvider(), connect(":memory:"))
    for route in app.routes:
        if isinstance(route, APIRoute):
            assert inspect.iscoroutinefunction(route.endpoint), f"{route.path} must be async def"
            for dep in route.dependant.dependencies:
                assert inspect.iscoroutinefunction(dep.call), f"{route.path} dependency {dep.call.__name__} must be async"


async def test_many_simultaneous_first_requests_for_one_new_user():
    conn = connect(":memory:")
    migrate(conn)
    app = create_app(Settings(scheduler_enabled=False, default_user="nobody"), FixtureProvider(), conn)
    threads: set[int] = set()
    real = deps.get_or_create_user

    def spy(c, name):
        threads.add(threading.get_ident())
        return real(c, name)

    deps.get_or_create_user = spy
    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
                rs = await asyncio.gather(*(client.get("/api/watchlists", headers={"x-fs-user": "newbie"}) for _ in range(40)))
    finally:
        deps.get_or_create_user = real
    assert all(r.status_code == 200 for r in rs), [r.text for r in rs if r.status_code != 200][:1]
    assert conn.execute("SELECT COUNT(*) FROM app_user WHERE username='newbie'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM watchlist WHERE kind='personal'").fetchone()[0] == 1
    assert threads == {threading.get_ident()}, "user lookup ran off the event-loop thread"


def test_get_or_create_user_is_idempotent():
    from app.services.audit import get_or_create_user

    conn = connect(":memory:")
    migrate(conn)
    ids = {get_or_create_user(conn, "x") for _ in range(5)}
    assert len(ids) == 1
