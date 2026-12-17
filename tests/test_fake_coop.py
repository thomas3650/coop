"""The fake Coop answers as the captured Coop does, from made-up values only."""

import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from fake_coop import (
    CLIENT_ID,
    CONSENT_CSRF_COOKIE,
    LOGIN_CSRF_COOKIE,
    REDIRECT_URI,
    SESSION_COOKIE,
    FakeCoop,
    RecordedRequest,
    challenge_of,
)
from yarl import URL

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


# The login pages, as capture 1 measured them, all on the fake's one origin.

WEB_VIEW_HEADERS = {"X-Requested-With": "dk.coop.coopplus", "Accept-Language": "da-DK"}
EMAIL = "test.person@example.invalid"


def _app_query(verifier: str) -> dict[str, str]:
    return {
        "response_type": "code",
        "scope": "openid offline_access shopping-list",
        "audience": "https://fake.invalid/shopping-list",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "state": "statestate12",
        "nonce": "noncenonce12",
        "code_challenge": challenge_of(verifier),
        "code_challenge_method": "S256",
        "app_installation_id": "00000000-0000-4000-8000-000000000000",
        "hideHeader": "true",
    }


def _jar_session(**kwargs: Any) -> aiohttp.ClientSession:
    # The fake listens on an IP address; the default jar keeps no cookie for one.
    return aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True), **kwargs)


@pytest.fixture
async def web_view() -> AsyncIterator[aiohttp.ClientSession]:
    async with _jar_session(headers=WEB_VIEW_HEADERS) as session:
        yield session


@pytest.fixture
async def browser() -> AsyncIterator[aiohttp.ClientSession]:
    async with _jar_session() as session:
        yield session


@pytest.fixture
def pages(fake: FakeCoop) -> FakeCoop:
    fake.login_pages = True
    return fake


def _set_cookies(resp: aiohttp.ClientResponse) -> dict[str, dict[str, str]]:
    """Each cookie the answer sets, with its attributes as sent, names lowercased."""
    cookies = {}
    for header in resp.headers.getall("Set-Cookie", []):
        pair, *attrs = header.split("; ")
        name, _, _ = pair.partition("=")
        cookies[name] = {
            key.lower(): value for key, _, value in (attr.partition("=") for attr in attrs)
        }
    return cookies


def _query_of(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def _hop(
    session: aiohttp.ClientSession, url: str, status: int = 302
) -> aiohttp.ClientResponse:
    async with session.get(url, allow_redirects=False) as resp:
        assert resp.status == status, url
        await resp.read()
        return resp


async def _start(web_view: aiohttp.ClientSession, base: str, verifier: str) -> str:
    """Authorize and the session hop; the login's challenge."""
    async with web_view.get(
        f"{base}/oauth2/auth", params=_app_query(verifier), allow_redirects=False
    ) as resp:
        assert resp.status == 302
        session_url = resp.headers["Location"]
    assert session_url.startswith(f"{base}/api/web/v1/session?")
    challenge = _query_of(session_url)["login_challenge"]
    resp = await _hop(web_view, session_url)
    assert resp.headers["Location"] == (f"{base}/ui/login/coopdk-login?login_challenge={challenge}")
    return challenge


def _email_body(email: str = EMAIL) -> dict[str, Any]:
    return {"memberId": None, "emailOrPhone": email, "hasLoginHint": False}


async def _email(
    web_view: aiohttp.ClientSession,
    base: str,
    challenge: str,
    *,
    body: Any = None,
    headers: dict[str, str] | None = None,
    data: str | None = None,
) -> tuple[int, Any]:
    sent = {"Origin": base, "Accept": "application/json, text/plain, */*"}
    if headers is not None:
        sent = headers
    url = f"{base}/api/web/v1/session/auth-redirect"
    params = {"login_challenge": challenge}
    if data is not None:
        request = web_view.post(url, params=params, headers=sent, data=data)
    else:
        payload = _email_body() if body is None else body
        request = web_view.post(url, params=params, headers=sent, json=payload)
    async with request as resp:
        text = await resp.text()
        return resp.status, (await resp.json() if resp.content_type == "application/json" else text)


async def _to_return(
    web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession, base: str, verifier: str
) -> str:
    """From the authorize request to the pasted address's `returnUrl`."""
    challenge = await _start(web_view, base, verifier)
    status, answer = await _email(web_view, base, challenge)
    assert status == 200
    redirect_url = _query_of(answer["redirectTo"])["redirect_url"]
    resp = await _hop(browser, _query_of(redirect_url)["url"])
    inner = _query_of(resp.headers["Location"])["redirect_url"]
    return _query_of(inner)["returnUrl"]


async def test_the_login_pages_lead_to_a_code(
    pages: FakeCoop,
    base: str,
    web_view: aiohttp.ClientSession,
    browser: aiohttp.ClientSession,
    http: aiohttp.ClientSession,
) -> None:
    verifier = "w" * 64
    query = _app_query(verifier)
    async with web_view.get(f"{base}/oauth2/auth", params=query, allow_redirects=False) as resp:
        assert resp.status == 302
        session_url = resp.headers["Location"]
        first_cookies = _set_cookies(resp)
    challenge = _query_of(session_url)["login_challenge"]
    assert urlsplit(session_url).path == "/api/web/v1/session"
    resp = await _hop(web_view, session_url)
    login_page = resp.headers["Location"]
    assert login_page == f"{base}/ui/login/coopdk-login?login_challenge={challenge}"
    async with web_view.get(login_page) as resp:
        assert resp.status == 200
        assert resp.content_type == "text/html"
    async with web_view.get(f"{base}/ui/config/config.json") as resp:
        assert resp.status == 200
        assert {"feature", "validation"} <= (await resp.json()).keys()

    status, answer = await _email(web_view, base, challenge)
    assert status == 200
    mit_id = answer["redirectTo"]
    assert mit_id.startswith(f"{base}/ui/login/coopdk-login/mit-id?")
    assert _query_of(mit_id)["full_name_masked"]
    redirect_url = _query_of(mit_id)["redirect_url"]
    assert redirect_url.startswith("https://app.coop.dk/mitid-authentication?")
    async with web_view.get(mit_id) as resp:
        assert resp.status == 200
        assert resp.content_type == "text/html"

    browser_url = _query_of(redirect_url)["url"]
    assert browser_url.startswith(f"{base}/api/web/v1/Session?")
    assert _query_of(browser_url)["login_challenge"] == challenge
    assert _query_of(browser_url)["metadata"]
    resp = await _hop(browser, browser_url)
    confirmation = resp.headers["Location"]
    assert confirmation.startswith(f"{base}/ui/login/coopdk-login/deep-link-confirmation?")
    async with browser.get(confirmation) as resp:
        assert resp.status == 200
    deep_link = _query_of(confirmation)["redirect_url"]
    assert deep_link.startswith("coop-member://callback/mitid-result?")
    return_url = _query_of(deep_link)["returnUrl"]
    assert return_url.startswith(f"{base}/oauth2/auth?")
    returned = _query_of(return_url)
    assert returned.pop("login_verifier")
    assert returned == query

    async with web_view.get(return_url, allow_redirects=False) as resp:
        assert resp.status == 302
        consent_url = resp.headers["Location"]
        second_cookies = _set_cookies(resp)
    assert consent_url.startswith(f"{base}/identity/account/consent?")
    assert _query_of(consent_url)["consent_challenge"]
    resp = await _hop(web_view, consent_url)
    final_url = resp.headers["Location"]
    assert final_url.startswith(f"{base}/oauth2/auth?")
    final = _query_of(final_url)
    assert final.pop("consent_verifier")
    assert final == query

    resp = await _hop(web_view, final_url, status=303)
    location = resp.headers["Location"]
    assert location.startswith(REDIRECT_URI + "?")
    redirect = _query_of(location)
    assert redirect["state"] == query["state"]
    assert (await _token(http, base, _code_form(redirect["code"], verifier)))[0] == 200

    assert set(first_cookies) == {LOGIN_CSRF_COOKIE}
    assert set(second_cookies) == {SESSION_COOKIE, CONSENT_CSRF_COOKIE}
    session_value = web_view.cookie_jar.filter_cookies(URL(f"{base}/oauth2/auth"))[
        SESSION_COOKIE
    ].value
    assert pages.issued_session_cookie() == session_value


async def test_the_login_cookies_carry_the_captured_attributes(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    assert LOGIN_CSRF_COOKIE.startswith("oauth2_authentication_csrf_")
    assert CONSENT_CSRF_COOKIE.startswith("oauth2_consent_csrf_")
    assert SESSION_COOKIE == "oauth2_authentication_session"
    async with web_view.get(
        f"{base}/oauth2/auth", params=_app_query("x" * 64), allow_redirects=False
    ) as resp:
        first = _set_cookies(resp)
    second_jar = _jar_session(headers=WEB_VIEW_HEADERS)
    async with second_jar:
        return_url = await _to_return(second_jar, browser, base, "x" * 64)
        async with second_jar.get(return_url, allow_redirects=False) as resp:
            second = _set_cookies(resp)
    common = {"path": "/oauth2", "httponly": "", "samesite": "None"}
    assert first[LOGIN_CSRF_COOKIE] == {**common, "max-age": "1800"}
    assert second[SESSION_COOKIE] == {**common, "max-age": "63072000"}
    assert second[CONSENT_CSRF_COOKIE] == {**common, "max-age": "1800"}


async def test_the_hops_send_what_the_capture_shows(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    return_url = await _to_return(web_view, browser, base, "y" * 64)
    resp = await _hop(web_view, return_url)
    resp = await _hop(web_view, resp.headers["Location"])
    await _hop(web_view, resp.headers["Location"], status=303)
    (email,) = pages.sent("POST", "/api/web/v1/session/auth-redirect")
    assert email.body == _email_body()
    assert email.headers["Origin"] == base
    assert email.headers["X-Requested-With"] == "dk.coop.coopplus"
    assert email.headers["Content-Type"] == "application/json"
    authorize = pages.sent("GET", "/oauth2/auth")
    assert "Cookie" not in authorize[0].headers
    with_verifier = next(r for r in authorize if "login_verifier" in r.query)
    assert LOGIN_CSRF_COOKIE in with_verifier.headers["Cookie"]
    with_consent = next(r for r in authorize if "consent_verifier" in r.query)
    for name in (LOGIN_CSRF_COOKIE, SESSION_COOKIE, CONSENT_CSRF_COOKIE):
        assert name in with_consent.headers["Cookie"]
    (session_hop,) = pages.sent("GET", "/api/web/v1/Session")
    assert "X-Requested-With" not in session_hop.headers


def _cookie_names(request: RecordedRequest) -> set[str]:
    header = request.headers.get("Cookie")
    if header is None:
        return set()
    return {pair.partition("=")[0] for pair in header.split("; ")}


async def test_only_the_authorize_hops_get_the_login_cookies(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession
) -> None:
    # The real auth host and login pages' host are two hosts; the fake serves both on one origin.
    async with _jar_session() as owner_browser:
        return_url = await _to_return(web_view, owner_browser, base, "k" * 64)
    resp = await _hop(web_view, return_url)
    resp = await _hop(web_view, resp.headers["Location"])
    await _hop(web_view, resp.headers["Location"], status=303)
    async with web_view.get(
        f"{base}/ui/login/coopdk-login", params={"login_challenge": "fake-lc-any"}
    ) as page:
        await page.read()
    async with web_view.get(f"{base}/ui/config/config.json") as page:
        await page.read()

    authorize = pages.sent("GET", "/oauth2/auth")
    assert [_cookie_names(r) for r in authorize] == [
        set(),
        {LOGIN_CSRF_COOKIE},
        {LOGIN_CSRF_COOKIE, SESSION_COOKIE, CONSENT_CSRF_COOKIE},
    ]
    login_pages = [
        r
        for r in pages.requests
        if r.path
        in {
            "/api/web/v1/session",
            "/ui/login/coopdk-login",
            "/ui/config/config.json",
            "/api/web/v1/session/auth-redirect",
            "/identity/account/consent",
        }
    ]
    assert {r.path for r in login_pages} == {
        "/api/web/v1/session",
        "/ui/login/coopdk-login",
        "/ui/config/config.json",
        "/api/web/v1/session/auth-redirect",
        "/identity/account/consent",
    }
    assert all("Cookie" not in r.headers for r in login_pages)


@pytest.mark.parametrize(
    ("change", "value"),
    [
        ("content_type", None),
        ("no_origin", None),
        ("origin", "http://elsewhere.invalid"),
        ("no_requested_with", None),
        ("requested_with", "com.android.chrome"),
        ("body", {**_email_body(), "extra": 1}),
        ("body", {"emailOrPhone": EMAIL, "hasLoginHint": False}),
        ("body", {**_email_body(), "memberId": "123"}),
        ("body", {**_email_body(), "hasLoginHint": True}),
        ("body", {**_email_body(), "hasLoginHint": 0}),
        ("body", {**_email_body(), "emailOrPhone": ""}),
        ("body", {**_email_body(), "emailOrPhone": 12345678}),
        ("body", [_email_body()]),
        ("challenge", "never-issued"),
    ],
)
async def test_the_email_call_refuses_what_the_web_view_would_not_send(
    pages: FakeCoop, base: str, change: str, value: Any
) -> None:
    headers = {"Origin": base, "Accept": "application/json, text/plain, */*"}
    view_headers = dict(WEB_VIEW_HEADERS)
    if change == "no_origin":
        del headers["Origin"]
    if change == "origin":
        headers["Origin"] = value
    if change == "no_requested_with":
        del view_headers["X-Requested-With"]
    if change == "requested_with":
        view_headers["X-Requested-With"] = value
    async with _jar_session(headers=view_headers) as web_view:
        challenge = await _start(web_view, base, "z" * 64)
        if change == "challenge":
            challenge = value
        if change == "content_type":
            status, answer = await _email(
                web_view, base, challenge, headers=headers, data=json.dumps(_email_body())
            )
        else:
            body = value if change == "body" else None
            status, answer = await _email(web_view, base, challenge, body=body, headers=headers)
    assert status == 400
    assert isinstance(answer, dict)
    assert "error" in answer


async def test_the_session_pages_refuse_an_unknown_challenge(
    pages: FakeCoop, base: str, browser: aiohttp.ClientSession
) -> None:
    for path, query in [
        ("/api/web/v1/session", {"login_challenge": "never-issued"}),
        ("/api/web/v1/Session", {"login_challenge": "never-issued", "metadata": "m"}),
        ("/identity/account/consent", {"consent_challenge": "never-issued"}),
    ]:
        async with browser.get(f"{base}{path}", params=query, allow_redirects=False) as resp:
            assert resp.status == 400, path


async def test_the_return_needs_the_csrf_cookie(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    return_url = await _to_return(web_view, browser, base, "a" * 64)
    async with _jar_session() as other:
        async with other.get(return_url, allow_redirects=False) as resp:
            assert resp.status == 400
            assert await resp.json() == {"error": "invalid_request"}
        other.cookie_jar.update_cookies({LOGIN_CSRF_COOKIE: "made-up-wrong"}, URL(base))
        async with other.get(return_url, allow_redirects=False) as resp:
            assert resp.status == 400
    # The login's own cookie still finishes it: the refusals did not use the verifier up.
    await _hop(web_view, return_url)


async def test_a_login_verifier_works_once(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    return_url = await _to_return(web_view, browser, base, "b" * 64)
    await _hop(web_view, return_url)
    async with web_view.get(return_url, allow_redirects=False) as resp:
        assert resp.status == 400
        assert await resp.json() == {"error": "invalid_request"}
    query = {k: v for k, v in _query_of(return_url).items() if k != "login_verifier"}
    query["login_verifier"] = "never-issued"
    async with web_view.get(f"{base}/oauth2/auth", params=query, allow_redirects=False) as resp:
        assert resp.status == 400


async def _to_final(
    web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession, base: str, verifier: str
) -> str:
    """From the authorize request to the authorize request with `consent_verifier`."""
    return_url = await _to_return(web_view, browser, base, verifier)
    resp = await _hop(web_view, return_url)
    resp = await _hop(web_view, resp.headers["Location"])
    return resp.headers["Location"]


async def test_a_consent_verifier_works_once(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    final_url = await _to_final(web_view, browser, base, "c" * 64)
    await _hop(web_view, final_url, status=303)
    async with web_view.get(final_url, allow_redirects=False) as resp:
        assert resp.status == 400
        assert await resp.json() == {"error": "invalid_request"}


async def test_a_consent_challenge_works_once(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, browser: aiohttp.ClientSession
) -> None:
    return_url = await _to_return(web_view, browser, base, "e" * 64)
    resp = await _hop(web_view, return_url)
    consent_url = resp.headers["Location"]
    await _hop(web_view, consent_url)
    await _hop(web_view, consent_url, status=400)


@pytest.mark.parametrize("missing", ["csrf", "session", "consent_csrf"])
async def test_the_consent_return_needs_all_three_cookies(
    pages: FakeCoop,
    base: str,
    web_view: aiohttp.ClientSession,
    browser: aiohttp.ClientSession,
    missing: str,
) -> None:
    final_url = await _to_final(web_view, browser, base, "d" * 64)
    name = {
        "csrf": LOGIN_CSRF_COOKIE,
        "session": SESSION_COOKIE,
        "consent_csrf": CONSENT_CSRF_COOKIE,
    }[missing]
    kept = {c.key: c.value for c in web_view.cookie_jar if c.key != name}
    async with _jar_session() as other:
        other.cookie_jar.update_cookies(kept, URL(base))
        async with other.get(final_url, allow_redirects=False) as resp:
            assert resp.status == 400
        other.cookie_jar.update_cookies({name: "made-up-wrong"}, URL(base))
        async with other.get(final_url, allow_redirects=False) as resp:
            assert resp.status == 400
    # The real cookies still finish it: the refusals did not use it up.
    await _hop(web_view, final_url, status=303)


async def test_the_bot_check_switch(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession
) -> None:
    challenge = await _start(web_view, base, "f" * 64)
    pages.login_bot_check = True
    async with web_view.get(
        f"{base}/ui/login/coopdk-login", params={"login_challenge": challenge}
    ) as resp:
        assert resp.status == 403
        assert resp.content_type == "text/html"
        assert "challenge" in (await resp.text()).lower()
    status, _ = await _email(web_view, base, challenge)
    assert status == 403


async def test_the_email_status_switch(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession
) -> None:
    challenge = await _start(web_view, base, "g" * 64)
    pages.login_email_status = 502
    assert await _email(web_view, base, challenge) == (502, {"error": "fake"})


async def test_the_email_shape_switch(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession
) -> None:
    challenge = await _start(web_view, base, "h" * 64)
    pages.login_email_shape = {"next": "somewhere"}
    assert await _email(web_view, base, challenge) == (200, {"next": "somewhere"})


async def test_without_the_login_pages_authorize_still_answers_at_once(
    fake: FakeCoop, base: str, web_view: aiohttp.ClientSession
) -> None:
    async with web_view.get(
        f"{base}/oauth2/auth", params=_app_query("i" * 64), allow_redirects=False
    ) as resp:
        assert resp.status == 303
        assert not _set_cookies(resp)
    assert fake.issued_session_cookie() is None


@pytest.mark.parametrize(
    ("key", "value"),
    [("state", "short"), ("code_challenge", ""), ("client_id", "other-app")],
)
async def test_the_login_pages_validate_the_authorize_request(
    pages: FakeCoop, base: str, web_view: aiohttp.ClientSession, key: str, value: str
) -> None:
    query = {**_app_query("j" * 64), key: value}
    async with web_view.get(f"{base}/oauth2/auth", params=query, allow_redirects=False) as resp:
        assert resp.status == 400
        assert not _set_cookies(resp)
