"""Helpers for the integration's tests: the loopback guard, a counter of the fake's requests in
flight, tokens the fake accepts, and made-up receipts one a day."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp import web
from fake_coop import FakeCoop, FakeReceipt

from custom_components.coop_dk.coop_client import Tokens


class OffLimitsRequest(Exception):
    """A test tried to reach a host other than 127.0.0.1."""


async def only_loopback(
    session: aiohttp.ClientSession,
    context: SimpleNamespace,
    params: aiohttp.TraceRequestStartParams,
) -> None:
    if params.url.host != "127.0.0.1":
        raise OffLimitsRequest(f"a test tried to reach {params.url.host}")


class InFlight:
    """Counts the fake's requests in flight, and can hold each one for `delay` seconds."""

    def __init__(self) -> None:
        self.now = 0
        self.most = 0
        self.delay = 0.0

    @web.middleware
    async def middleware(
        self, request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]
    ) -> web.StreamResponse:
        self.now += 1
        self.most = max(self.most, self.now)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            return await handler(request)
        finally:
            self.now -= 1


def logged_in(fake: FakeCoop, *, expires_in: float = 3600) -> Tokens:
    """Tokens the fake accepts, as a finished login would hold."""
    access, refresh = fake.issue_tokens()
    expires_at = time.time() + expires_in
    return Tokens(
        access_token=access, refresh_token=refresh, expires_at=expires_at, refresh_at=expires_at
    )


def daily_receipts(fake: FakeCoop, count: int) -> None:
    """`count` made-up receipts, one a day at noon, newest first, from 1 December 2026 back. Their
    pages are the first default receipt's page, so each one parses."""
    page = fake.receipts[0].page
    newest = datetime(2026, 12, 1, 12, 0)
    fake.receipts = [
        FakeReceipt(
            f"rcpt-{n:04d}",
            (newest - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Opdigtet Butik",
            40.0,
            page,
        )
        for n in range(count)
    ]


class PageClock:
    """A clock that moves only when a pause sleeps: each pause is recorded and moves it on by its
    seconds at once, so a test sees every wait without spending it."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.pauses: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)


def no_page_pause(monkeypatch: pytest.MonkeyPatch) -> PageClock:
    """The pauses of a walk, between its pages and before a walk that follows another, are
    recorded on a `PageClock` instead of waited out. The integration's copy of the client is a
    module of its own, so it is patched there."""
    clock = PageClock()
    monkeypatch.setattr("custom_components.coop_dk.coop_client.receipts.sleep", clock.sleep)
    monkeypatch.setattr("custom_components.coop_dk.hub.sleep", clock.sleep)
    monkeypatch.setattr("custom_components.coop_dk.hub.monotonic", clock.monotonic)
    return clock
