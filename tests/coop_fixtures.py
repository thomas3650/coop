"""Fixtures for the integration's tests: an in-process fake Coop, and HTTP sessions that reach
nothing but 127.0.0.1. A test module loads them with `pytest_plugins = ["coop_fixtures"]`.

The integration's modules get Home Assistant's shared HTTP session from one name each; the
`ha_http` fixture replaces it with the loopback-only session, and the email login's own sessions
with loopback-only ones the test can inspect, so no test can reach the real Coop.
"""

from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from coop_helpers import InFlight, only_loopback
from fake_coop import FakeCoop


@pytest.fixture
def fake() -> FakeCoop:
    return FakeCoop()


@pytest.fixture
def in_flight() -> InFlight:
    return InFlight()


@pytest.fixture
async def fake_base(
    fake: FakeCoop, in_flight: InFlight, socket_enabled: None
) -> AsyncIterator[str]:
    """The fake Coop on 127.0.0.1; connects elsewhere stay blocked by pytest-socket."""
    app = fake.app()
    app.middlewares.insert(0, in_flight.middleware)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        yield f"http://127.0.0.1:{server.port}"
    finally:
        await server.close()


@pytest.fixture
def config_url(fake_base: str) -> str:
    return f"{fake_base}/appconfig/v1/AppConfiguration"


@pytest.fixture(autouse=True)
def _config_url_is_the_fake(
    monkeypatch: pytest.MonkeyPatch, config_url: str, fake_base: str
) -> None:
    """The integration reads the remote configuration and expects the login pages at the fake
    Coop, never the real one."""
    monkeypatch.setattr("custom_components.coop_dk.const.CONFIG_URL", config_url)
    monkeypatch.setattr("custom_components.coop_dk.const.LOGIN_PAGE_ORIGIN", fake_base)


@pytest.fixture
async def http(socket_enabled: None) -> AsyncIterator[aiohttp.ClientSession]:
    trace = aiohttp.TraceConfig()
    trace.on_request_start.append(only_loopback)
    async with aiohttp.ClientSession(trace_configs=[trace]) as session:
        yield session


@pytest.fixture
async def login_sessions(socket_enabled: None) -> AsyncIterator[list[aiohttp.ClientSession]]:
    """The email login's own sessions, in the order the flow made them; any left open is closed
    after the test."""
    sessions: list[aiohttp.ClientSession] = []
    yield sessions
    for session in sessions:
        if not session.closed:
            await session.close()


@pytest.fixture
def ha_http(http: aiohttp.ClientSession, login_sessions: list[aiohttp.ClientSession]) -> Any:
    """Home Assistant's shared session, as the integration gets it, is the loopback-only one; each
    email login gets a loopback-only session of its own, recorded in `login_sessions`."""

    def shared(*args: Any, **kwargs: Any) -> aiohttp.ClientSession:
        return http

    def login_session() -> aiohttp.ClientSession:
        # As the flow's own, but its jar keeps the cookies of the fake, which listens on an IP
        # address, where the default jar keeps none.
        trace = aiohttp.TraceConfig()
        trace.on_request_start.append(only_loopback)
        session = aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(unsafe=True), trace_configs=[trace]
        )
        login_sessions.append(session)
        return session

    with (
        patch("custom_components.coop_dk.async_get_clientsession", shared),
        patch("custom_components.coop_dk.config_flow.async_get_clientsession", shared),
        patch("custom_components.coop_dk.config_flow._attempt_session", login_session),
    ):
        yield http
