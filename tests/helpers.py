"""Shared test doubles."""
import asyncio
from datetime import date

from app.providers.fixture import FixtureProvider


class Spy:
    """Wraps FixtureProvider: records get_bars ranges, can inject failures and latency."""

    name = "fixture"

    def __init__(self, now):
        self.inner = FixtureProvider(now=now)
        self.bar_calls: list[tuple[date, date]] = []
        self.fail: list[Exception] = []
        self.outage: Exception | None = None      # every get_bars fails while set (a provider outage)
        self.delay = 0.0

    def set_now(self, now):
        self.inner._now = now

    async def resolve(self, m):
        return await self.inner.resolve(m)

    async def get_bars(self, inst, interval, start, end):
        self.bar_calls.append((start, end))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.outage:
            raise self.outage
        if self.fail:
            raise self.fail.pop(0)
        return await self.inner.get_bars(inst, interval, start, end)

    async def get_corporate_actions(self, inst, start, end):
        return await self.inner.get_corporate_actions(inst, start, end)

    async def get_fx(self, base, quote, start, end):
        return await self.inner.get_fx(base, quote, start, end)

    async def search(self, q):
        return await self.inner.search(q)

    async def get_quote(self, inst):
        return await self.inner.get_quote(inst)

    def capabilities(self):
        return self.inner.capabilities()
