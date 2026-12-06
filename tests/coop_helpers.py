"""Helpers for the integration's tests: the loopback guard, a counter of the fake's requests in
flight, and tokens the fake accepts."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import aiohttp
from aiohttp import web
from fake_coop import FakeCoop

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
    return Tokens(access_token=access, refresh_token=refresh, expires_at=time.time() + expires_in)
