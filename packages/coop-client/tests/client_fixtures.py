"""Fixtures for the client's tests: an in-process fake Coop, and an HTTP session that can reach
nothing else. A test module loads them with `pytest_plugins = ["client_fixtures"]`.

No test here touches the real Coop: the session fails a test on any request to a host other than
127.0.0.1, on top of the socket guard the Home Assistant test plugin sets up.
"""

from collections.abc import AsyncIterator
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from coop_client.config import RemoteConfiguration, fetch_remote_configuration
from fake_coop import FakeCoop
from loopback_guard import OffLimitsRequest


async def _only_loopback(
    session: aiohttp.ClientSession,
    context: SimpleNamespace,
    params: aiohttp.TraceRequestStartParams,
) -> None:
    if params.url.host != "127.0.0.1":
        raise OffLimitsRequest(f"a test tried to reach {params.url.host}")


@pytest.fixture
def fake() -> FakeCoop:
    return FakeCoop()


@pytest.fixture
async def fake_base(fake: FakeCoop, socket_enabled: None) -> AsyncIterator[str]:
    """The fake Coop on 127.0.0.1; connects elsewhere stay blocked by pytest-socket."""
    server = TestServer(fake.app(), host="127.0.0.1")
    await server.start_server()
    try:
        yield f"http://127.0.0.1:{server.port}"
    finally:
        await server.close()


@pytest.fixture
def config_url(fake_base: str) -> str:
    return f"{fake_base}/appconfig/v1/AppConfiguration"


@pytest.fixture
async def http(socket_enabled: None) -> AsyncIterator[aiohttp.ClientSession]:
    trace = aiohttp.TraceConfig()
    trace.on_request_start.append(_only_loopback)
    async with aiohttp.ClientSession(trace_configs=[trace]) as session:
        yield session


@pytest.fixture
async def config(
    http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> RemoteConfiguration:
    configuration = await fetch_remote_configuration(http, config_url)
    fake.requests.clear()
    return configuration
