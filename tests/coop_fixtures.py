"""Fixtures for the integration's tests: an in-process fake Coop, and HTTP sessions that reach
nothing but 127.0.0.1. A test module loads them with `pytest_plugins = ["coop_fixtures"]`.

The integration's modules get Home Assistant's shared HTTP session from one name each; the
`ha_http` fixture replaces it with the loopback-only session, so no test can reach the real Coop.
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
def _config_url_is_the_fake(monkeypatch: pytest.MonkeyPatch, config_url: str) -> None:
    """The integration reads the remote configuration from the fake Coop, never the real one."""
    monkeypatch.setattr("custom_components.coop_dk.const.CONFIG_URL", config_url)


@pytest.fixture
async def http(socket_enabled: None) -> AsyncIterator[aiohttp.ClientSession]:
    trace = aiohttp.TraceConfig()
    trace.on_request_start.append(only_loopback)
    async with aiohttp.ClientSession(trace_configs=[trace]) as session:
        yield session


@pytest.fixture
def ha_http(http: aiohttp.ClientSession) -> Any:
    """Home Assistant's shared session, as the integration gets it, is the loopback-only one."""

    def shared(*args: Any, **kwargs: Any) -> aiohttp.ClientSession:
        return http

    with (
        patch("custom_components.coop_dk.async_get_clientsession", shared),
        patch("custom_components.coop_dk.config_flow.async_get_clientsession", shared),
    ):
        yield http
