"""The capped read every call uses."""

import asyncio
from collections.abc import AsyncIterator

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from coop_client import _http
from coop_client.errors import TemporaryFailure

pytest_plugins = ["client_fixtures"]


@pytest.fixture
async def stalling_server(socket_enabled: None) -> AsyncIterator[str]:
    """Declares a body over the limit, sends a few bytes, then stalls."""
    release = asyncio.Event()

    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse()
        response.content_length = _http.MAX_BODY + 1
        await response.prepare(request)
        await response.write(b"x" * 10)
        await release.wait()
        return response

    app = web.Application()
    app.router.add_get("/big", handler)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        yield f"http://127.0.0.1:{server.port}/big"
    finally:
        release.set()
        await server.close()


async def test_a_declared_length_over_the_limit_is_refused_unread(
    http: aiohttp.ClientSession, stalling_server: str
) -> None:
    async with asyncio.timeout(2):
        async with http.get(stalling_server) as response:
            with pytest.raises(TemporaryFailure):
                await _http.read_capped(response)


async def test_a_body_within_the_limit_is_read(http: aiohttp.ClientSession, fake_base: str) -> None:
    async with http.get(f"{fake_base}/appconfig/v1/AppConfiguration") as response:
        assert (await _http.read_capped(response)).startswith(b"{")
