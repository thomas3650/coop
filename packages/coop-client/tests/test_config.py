"""The remote configuration: fetched once per start, without a token, parsed into what the login
and the calls need."""

import asyncio
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from coop_client.config import (
    DEFAULT_URL,
    RemoteConfiguration,
    fetch_remote_configuration,
    parse_remote_configuration,
)
from coop_client.errors import TemporaryFailure

pytest_plugins = ["client_fixtures"]
from fake_coop import FakeCoop
from loopback_guard import OffLimitsRequest


async def test_parses_the_fields(
    http: aiohttp.ClientSession, config_url: str, fake_base: str
) -> None:
    config = await fetch_remote_configuration(http, config_url)
    assert config.authorization_endpoint == f"{fake_base}/oauth2/auth"
    assert config.token_endpoint == f"{fake_base}/oauth2/token"
    assert config.client_id == "mobile-app"
    assert config.redirect_uri == "https://mobile-app/auth-redirect"
    assert config.shopping_list_base_url == f"{fake_base}/shopping-list/mobile-app/"
    assert config.receipts_base_url == f"{fake_base}/receipt-integration/coopdk/mobile-app/"
    assert "openid" in config.scope.split()
    assert "offline_access" in config.scope.split()
    assert "https://api.coopdk.lobyco.net/shopping-list" in config.audiences
    assert "https://api.coopdk.lobyco.net/receipts" in config.audiences


async def test_request_carries_the_action_name_and_no_token(
    http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    await fetch_remote_configuration(http, config_url)
    (sent,) = fake.requests
    assert sent.method == "GET"
    assert sent.headers["X-ActionName"] == "AppConfiguration"
    assert "Authorization" not in sent.headers
    assert sent.headers["User-Agent"].startswith("Dalvik/")
    assert sent.headers["Accept-Language"] == "da-DK"


def test_the_default_url_is_the_app_s() -> None:
    assert DEFAULT_URL == "https://api.coopdk.lobyco.net/appconfig/v1/AppConfiguration"


async def test_the_default_url_is_off_limits_in_tests(http: aiohttp.ClientSession) -> None:
    with pytest.raises(OffLimitsRequest):
        await fetch_remote_configuration(http)


def _payload(base: str = "https://auth.example.test") -> dict[str, Any]:
    return {
        "data": {
            "oidc": {
                "configuration": {
                    "authorizationEndpoint": f"{base}/oauth2/auth",
                    "tokenEndpoint": f"{base}/oauth2/token",
                },
                "client": {
                    "clientId": "mobile-app",
                    "redirectUris": ["https://mobile-app/auth-redirect"],
                },
            },
            "endpoints": {
                "shoppingListV2": {"baseUrl": "https://api.example.test/shopping-list/mobile-app"}
            },
        }
    }


def test_parse_a_valid_payload() -> None:
    config = parse_remote_configuration(_payload())
    assert isinstance(config, RemoteConfiguration)
    assert config.receipts_base_url == (
        "https://api.example.test/receipt-integration/coopdk/mobile-app/"
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p["data"].pop("oidc"),
        lambda p: p["data"]["endpoints"].pop("shoppingListV2"),
        lambda p: p["data"]["oidc"]["client"].update(redirectUris=[]),
        lambda p: p["data"]["oidc"]["client"].update(clientId=7),
        lambda p: p["data"]["oidc"]["configuration"].update(tokenEndpoint="not a url"),
        lambda p: p["data"]["oidc"]["configuration"].update(
            tokenEndpoint="http://auth.example.test/oauth2/token"
        ),
        lambda p: p["data"]["endpoints"]["shoppingListV2"].update(baseUrl="ftp://x.test/list"),
        lambda p: p.pop("data"),
    ],
    ids=[
        "no-oidc",
        "no-shopping-list",
        "no-redirect-uri",
        "client-id-not-text",
        "endpoint-not-a-url",
        "plain-http-off-loopback",
        "list-not-http",
        "no-data",
    ],
)
def test_a_payload_missing_a_part_is_a_temporary_failure(mutate: Any) -> None:
    payload = _payload()
    mutate(payload)
    with pytest.raises(TemporaryFailure):
        parse_remote_configuration(payload)


def test_plain_http_is_accepted_on_loopback_only() -> None:
    base = "http://127.0.0.1:8765"
    config = parse_remote_configuration(_payload(base))
    assert config.token_endpoint == f"{base}/oauth2/token"


async def test_a_5xx_is_a_temporary_failure(
    http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    with pytest.raises(TemporaryFailure):
        await fetch_remote_configuration(http, config_url)


async def test_a_body_that_is_not_json_is_a_temporary_failure(
    http: aiohttp.ClientSession,
) -> None:
    async def handler(request: web.Request) -> web.Response:
        return web.Response(text="<html>maintenance</html>", content_type="text/html")

    app = web.Application()
    app.router.add_get("/c", handler)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        with pytest.raises(TemporaryFailure):
            await fetch_remote_configuration(http, f"http://127.0.0.1:{server.port}/c")
    finally:
        await server.close()


async def test_a_timeout_is_a_temporary_failure(
    http: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def slow(request: web.Request) -> web.Response:
        await asyncio.sleep(1)
        return web.json_response(_payload())

    app = web.Application()
    app.router.add_get("/c", slow)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    monkeypatch.setattr("coop_client._http.TIMEOUT", aiohttp.ClientTimeout(total=0.05))
    try:
        with pytest.raises(TemporaryFailure):
            await fetch_remote_configuration(http, f"http://127.0.0.1:{server.port}/c")
    finally:
        await server.close()


async def test_a_refused_connection_is_a_temporary_failure(http: aiohttp.ClientSession) -> None:
    server = TestServer(web.Application(), host="127.0.0.1")
    await server.start_server()
    port = server.port
    await server.close()
    with pytest.raises(TemporaryFailure):
        await fetch_remote_configuration(http, f"http://127.0.0.1:{port}/c")


async def test_an_error_status_is_refused_even_with_a_valid_body(
    http: aiohttp.ClientSession,
) -> None:
    async def handler(request: web.Request) -> web.Response:
        return web.json_response(_payload("http://127.0.0.1:1"), status=500)

    app = web.Application()
    app.router.add_get("/c", handler)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        with pytest.raises(TemporaryFailure):
            await fetch_remote_configuration(http, f"http://127.0.0.1:{server.port}/c")
    finally:
        await server.close()
