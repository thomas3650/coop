"""The fake Coop answers as the captured Coop does, from made-up values only."""

from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from fake_coop import CLIENT_ID, REDIRECT_URI, FakeCoop, challenge_of

pytestmark = pytest.mark.usefixtures("socket_enabled")


@pytest.fixture
def fake() -> FakeCoop:
    return FakeCoop()


@pytest.fixture
async def base(fake: FakeCoop) -> AsyncIterator[str]:
    server = TestServer(fake.app(), host="127.0.0.1")
    await server.start_server()
    try:
        yield f"http://127.0.0.1:{server.port}"
    finally:
        await server.close()


@pytest.fixture
async def http() -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as session:
        yield session


async def test_config_points_every_endpoint_at_the_fake(
    base: str, http: aiohttp.ClientSession
) -> None:
    async with http.get(f"{base}/appconfig/v1/AppConfiguration") as resp:
        data = (await resp.json())["data"]
    oidc = data["oidc"]
    assert oidc["configuration"]["authorizationEndpoint"] == f"{base}/oauth2/auth"
    assert oidc["configuration"]["tokenEndpoint"] == f"{base}/oauth2/token"
    assert oidc["client"] == {"clientId": CLIENT_ID, "redirectUris": [REDIRECT_URI]}
    assert data["endpoints"]["shoppingListV2"]["baseUrl"] == f"{base}/shopping-list/mobile-app"


async def _token(http: aiohttp.ClientSession, base: str, form: dict[str, str]) -> tuple[int, Any]:
    async with http.post(f"{base}/oauth2/token", data=form) as resp:
        return resp.status, await resp.json()


def _code_form(code: str, verifier: str) -> dict[str, str]:
    return {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": CLIENT_ID,
        "code_verifier": verifier,
        "redirect_uri": REDIRECT_URI,
    }


async def test_code_exchange_checks_the_verifier(
    fake: FakeCoop, base: str, http: aiohttp.ClientSession
) -> None:
    fake.prime_code("code-a", "verifier-a" * 5)
    status, _ = await _token(http, base, _code_form("code-a", "other-verifier" * 4))
    assert status == 400
    fake.prime_code("code-b", "verifier-b" * 5)
    status, answer = await _token(http, base, _code_form("code-b", "verifier-b" * 5))
    assert status == 200
    assert {"access_token", "refresh_token", "expires_in"} <= answer.keys()


async def test_a_code_works_once(fake: FakeCoop, base: str, http: aiohttp.ClientSession) -> None:
    fake.prime_code("code-c", "verifier-c" * 5)
    assert (await _token(http, base, _code_form("code-c", "verifier-c" * 5)))[0] == 200
    assert (await _token(http, base, _code_form("code-c", "verifier-c" * 5)))[0] == 400


async def test_refresh_rotates_and_refuses_reuse(
    fake: FakeCoop, base: str, http: aiohttp.ClientSession
) -> None:
    _, old = fake.issue_tokens()
    form = {"grant_type": "refresh_token", "refresh_token": old, "client_id": CLIENT_ID}
    status, answer = await _token(http, base, form)
    assert status == 200
    assert answer["refresh_token"] != old
    assert fake.refresh_token_used(old)
    status, answer = await _token(http, base, form)
    assert (status, answer) == (400, {"error": "invalid_grant"})


async def test_unknown_refresh_token_is_invalid_grant(
    base: str, http: aiohttp.ClientSession
) -> None:
    form = {"grant_type": "refresh_token", "refresh_token": "never-issued", "client_id": CLIENT_ID}
    assert await _token(http, base, form) == (400, {"error": "invalid_grant"})


async def test_the_switch_makes_it_answer_503(
    fake: FakeCoop, base: str, http: aiohttp.ClientSession
) -> None:
    fake.fail_with = 503
    async with http.get(f"{base}/appconfig/v1/AppConfiguration") as resp:
        assert resp.status == 503


async def test_authorize_answers_a_code_bound_to_the_challenge(
    fake: FakeCoop, base: str, http: aiohttp.ClientSession
) -> None:
    verifier = "v" * 64
    query = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "state": "abcdefghijkl",
        "code_challenge": challenge_of(verifier),
        "code_challenge_method": "S256",
    }
    async with http.get(f"{base}/oauth2/auth", params=query, allow_redirects=False) as resp:
        assert resp.status == 303
        location = resp.headers["Location"]
    assert location.startswith(REDIRECT_URI + "?")
    code = parse_qs(urlsplit(location).query)["code"][0]
    assert (await _token(http, base, _code_form(code, verifier)))[0] == 200


async def test_list_calls_need_a_valid_bearer(
    fake: FakeCoop, base: str, http: aiohttp.ClientSession
) -> None:
    url = f"{base}/shopping-list/mobile-app/v1/shopping-lists"
    async with http.get(url) as resp:
        assert resp.status == 401
    access, _ = fake.issue_tokens()
    async with http.get(url, headers={"Authorization": f"Bearer {access}"}) as resp:
        assert resp.status == 200
    fake.revoke_access_tokens()
    async with http.get(url, headers={"Authorization": f"Bearer {access}"}) as resp:
        assert resp.status == 401


async def test_delete_is_refused(fake: FakeCoop, base: str, http: aiohttp.ClientSession) -> None:
    access, _ = fake.issue_tokens()
    url = f"{base}/shopping-list/mobile-app/v1/shopping-lists/1001/items/2001"
    async with http.delete(url, headers={"Authorization": f"Bearer {access}"}) as resp:
        assert resp.status == 405
    assert 2001 in fake.lists[1001].items
