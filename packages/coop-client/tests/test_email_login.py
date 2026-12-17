"""The email login, against the fake Coop's login pages.

The fake serves the auth host and the login pages' host on one origin; every value is made up.
A second session plays the owner's browser, which opens the MitID link and stops at the deep-link
confirmation page, whose address the owner pastes.
"""

import json
import logging
import socket
from collections.abc import AsyncIterator, Callable
from dataclasses import FrozenInstanceError, dataclass
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from coop_client.config import RemoteConfiguration
from coop_client.email_login import (
    LOGIN_PAGE_ORIGIN,
    EmailLogin,
    EmailLoginResult,
    finish_email_login,
    start_email_login,
)
from coop_client.errors import (
    BadRedirectAddress,
    EarlierLoginAddress,
    EmailLoginUnavailable,
    TemporaryFailure,
)
from coop_client.login import LoginRequest, begin_login
from coop_client.tokens import Tokens
from fake_coop import (
    CONSENT_CSRF_COOKIE,
    LOGIN_CSRF_COOKIE,
    SESSION_COOKIE,
    FakeCoop,
    RecordedRequest,
)
from loopback_guard import OffLimitsRequest

pytest_plugins = ["client_fixtures"]

EMAIL = "test.person@example.invalid"
INSTALLATION = "AbCdEfGhIjKlMnOpQrStUv"
NOW = 1000.0
FAKE_ID_TOKEN = "fake-id-token"  # noqa: S105 -- the fake's made-up id_token
WEBVIEW_UA = (
    "Mozilla/5.0 (Linux; Android 14; sdk_gphone64_arm64 Build/UE1A.230829.050; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/113.0.5672.136 Mobile Safari/537.36"
)
NAVIGATE = {
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": WEBVIEW_UA,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,"
        "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"
    ),
    "Accept-Language": "da-DK",
    "X-Requested-With": "dk.coop.coopplus",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-User": "?1",
    "Sec-Fetch-Dest": "document",
}
CONFIG_JSON = {
    "User-Agent": WEBVIEW_UA,
    "Accept": "*/*",
    "X-Requested-With": "dk.coop.coopplus",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Accept-Language": "da-DK,da;q=0.9,en-US;q=0.8,en;q=0.7",
}
# Headers aiohttp adds itself, which the web view also sends in its own form.
TRANSPORT = {"Host", "Accept-Encoding", "Content-Length"}
ALL_COOKIES = {LOGIN_CSRF_COOKIE, SESSION_COOKIE, CONSENT_CSRF_COOKIE}

Tamper = Callable[[web.Request, web.StreamResponse], None]


@pytest.fixture
def fake() -> FakeCoop:
    pages = FakeCoop()
    pages.login_pages = True
    return pages


@pytest.fixture
def tampers() -> list[Tamper]:
    """Changes a test makes to the fake's answers, as they leave it."""
    return []


@pytest.fixture
async def fake_base(
    fake: FakeCoop, tampers: list[Tamper], socket_enabled: None
) -> AsyncIterator[str]:
    app = fake.app()

    @web.middleware
    async def tamper(request: web.Request, handler: Any) -> web.StreamResponse:
        # Inside the fake's recorder, so a tampered request is still in its log.
        try:
            response: web.StreamResponse = await handler(request)
        except web.HTTPException as redirect:
            response = web.Response(status=redirect.status, headers=redirect.headers)
        for change in tampers:
            change(request, response)
        return response

    app.middlewares.append(tamper)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    try:
        yield f"http://127.0.0.1:{server.port}"
    finally:
        await server.close()


async def _only_loopback(
    session: aiohttp.ClientSession,
    context: SimpleNamespace,
    params: aiohttp.TraceRequestStartParams,
) -> None:
    if params.url.host != "127.0.0.1":
        raise OffLimitsRequest(f"a test tried to reach {params.url.host}")


def _jar_session() -> aiohttp.ClientSession:
    # The fake listens on an IP address; the default jar keeps no cookie for one.
    trace = aiohttp.TraceConfig()
    trace.on_request_start.append(_only_loopback)
    return aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True), trace_configs=[trace])


@pytest.fixture
async def login_http(socket_enabled: None) -> AsyncIterator[aiohttp.ClientSession]:
    """The login's own session."""
    async with _jar_session() as session:
        yield session


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def _owner_approves(mitid_url: str) -> str:
    """The owner's browser: MitID, then the deep-link confirmation page's address."""
    async with _jar_session() as browser, browser.get(mitid_url, allow_redirects=False) as resp:
        assert resp.status == 302
        return resp.headers["Location"]


async def _start(http: aiohttp.ClientSession, config: RemoteConfiguration, base: str) -> EmailLogin:
    return await start_email_login(http, config, INSTALLATION, EMAIL, login_page_origin=base)


async def _finish(
    http: aiohttp.ClientSession, config: RemoteConfiguration, login: EmailLogin, pasted: str
) -> EmailLoginResult:
    return await finish_email_login(http, config, login, pasted, now=lambda: NOW)


def _cookie_names(request: RecordedRequest) -> set[str]:
    header = request.headers.get("Cookie")
    if header is None:
        return set()
    return {pair.partition("=")[0] for pair in header.split("; ")}


def _sent_headers(request: RecordedRequest) -> dict[str, str]:
    return {k: v for k, v in request.headers.items() if k not in TRANSPORT | {"Cookie"}}


def _hop(request: RecordedRequest) -> tuple[str, str]:
    return request.method, request.path


# The whole login.


async def test_the_email_login_ends_with_tokens_the_id_token_and_the_session_cookie(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
) -> None:
    login = await _start(login_http, config, fake_base)
    assert login.login_page_origin == fake_base
    assert login.mitid_url.startswith(f"{fake_base}/api/web/v1/Session?")
    started = list(fake.requests)
    pasted = await _owner_approves(login.mitid_url)
    browser_hops = len(fake.requests) - len(started)
    result = await _finish(login_http, config, login, pasted)

    assert isinstance(result.tokens, Tokens)
    assert result.tokens.access_token.startswith("fake-at-")
    assert result.tokens.refresh_token.startswith("fake-rt-")
    assert result.tokens.expires_at == NOW + 604799
    assert result.id_token == FAKE_ID_TOKEN
    assert result.session_cookie == fake.issued_session_cookie()
    assert result.session_cookie
    assert result.session_expires_at == NOW + 63072000

    assert browser_hops == 1
    finished = fake.requests[len(started) + browser_hops :]
    assert [_hop(r) for r in started] == [
        ("GET", "/oauth2/auth"),
        ("GET", "/api/web/v1/session"),
        ("GET", "/ui/login/coopdk-login"),
        ("GET", "/ui/config/config.json"),
        ("POST", "/api/web/v1/session/auth-redirect"),
    ]
    assert [_hop(r) for r in finished] == [
        ("GET", "/oauth2/auth"),
        ("GET", "/identity/account/consent"),
        ("GET", "/oauth2/auth"),
        ("POST", "/oauth2/token"),
    ]
    authorize, session, page, config_json, email = started
    returned, consent, consented, exchange = finished

    assert authorize.query["state"] == login.request.state
    assert "login_verifier" in returned.query
    assert "consent_verifier" in consented.query
    challenge = session.query["login_challenge"]
    assert page.query == {"login_challenge": challenge}
    assert email.query == {"login_challenge": challenge}
    assert config_json.query == {}

    for navigation in (authorize, session, page, returned, consent, consented):
        assert _sent_headers(navigation) == NAVIGATE, navigation.path
        assert list(_sent_headers(navigation)) == list(NAVIGATE), navigation.path
    assert _sent_headers(config_json) == CONFIG_JSON
    assert list(_sent_headers(config_json)) == list(CONFIG_JSON)
    email_headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "da-DK",
        "User-Agent": WEBVIEW_UA,
        "Content-Type": "application/json",
        "Origin": fake_base,
        "X-Requested-With": "dk.coop.coopplus",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
    }
    assert _sent_headers(email) == email_headers
    assert list(_sent_headers(email)) == list(email_headers)
    assert email.body == {"memberId": None, "emailOrPhone": EMAIL, "hasLoginHint": False}

    assert [_cookie_names(r) for r in (authorize, returned, consented)] == [
        set(),
        {LOGIN_CSRF_COOKIE},
        ALL_COOKIES,
    ]
    for login_page in (session, page, config_json, email, consent):
        assert "Cookie" not in login_page.headers, login_page.path

    assert "Cookie" not in exchange.headers
    assert exchange.headers["User-Agent"].startswith("Dalvik/")
    assert exchange.headers["Accept-Language"] == "da-DK"
    assert exchange.form is not None
    assert exchange.form["grant_type"] == "authorization_code"
    assert exchange.form["code_verifier"] == login.request.code_verifier


async def test_the_email_is_sent_as_the_login_page_sends_it(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
) -> None:
    await start_email_login(
        login_http, config, INSTALLATION, f"  {EMAIL}\n", login_page_origin=fake_base
    )
    (email,) = fake.sent("POST", "/api/web/v1/session/auth-redirect")
    assert email.body == {"memberId": None, "emailOrPhone": EMAIL, "hasLoginHint": False}


@pytest.mark.parametrize("typed", ["", "   "])
async def test_an_empty_email_sends_nothing(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    typed: str,
) -> None:
    with pytest.raises(ValueError, match="empty"):
        await start_email_login(
            login_http, config, INSTALLATION, typed, login_page_origin=fake_base
        )
    assert fake.requests == []


async def test_the_app_link_pasted_works_the_same(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
) -> None:
    login = await _start(login_http, config, fake_base)
    confirmation = await _owner_approves(login.mitid_url)
    app_link = _query(confirmation)["redirect_url"]
    assert app_link.startswith("coop-member://callback/mitid-result?")
    result = await _finish(login_http, config, login, f" {app_link} ")
    assert result.session_cookie == fake.issued_session_cookie()
    assert result.id_token == FAKE_ID_TOKEN


def test_the_login_page_origin_is_coop_s() -> None:
    assert LOGIN_PAGE_ORIGIN == "https://idp.coopdk.lobyco.net"


# The pasted address.


def _other_login_s_app_link(config: RemoteConfiguration, login: EmailLogin) -> str:
    other = begin_login(config, INSTALLATION)
    back = other.url + "&" + urlencode({"login_verifier": "made-up-verifier"})
    return "coop-member://callback/mitid-result?" + urlencode({"returnUrl": back})


@pytest.mark.parametrize(
    ("pasted", "error"),
    [
        ("other_login", EarlierLoginAddress),
        ("not_an_address", BadRedirectAddress),
        ("mitid_hand_off", BadRedirectAddress),
        ("final_address", BadRedirectAddress),
        ("no_verifier", BadRedirectAddress),
    ],
)
async def test_a_paste_that_does_not_end_this_login_s_mitid_step_sends_nothing(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    pasted: str,
    error: type[Exception],
) -> None:
    login = await _start(login_http, config, fake_base)
    confirmation = await _owner_approves(login.mitid_url)
    app_link = _query(confirmation)["redirect_url"]
    return_url = _query(app_link)["returnUrl"]
    address = {
        "other_login": _other_login_s_app_link(config, login),
        "not_an_address": "hello there",
        "mitid_hand_off": "https://app.coop.dk/mitid-authentication?"
        + urlencode({"url": login.mitid_url}),
        "final_address": config.redirect_uri
        + "?"
        + urlencode({"code": "made-up-code", "state": login.request.state}),
        "no_verifier": "coop-member://callback/mitid-result?"
        + urlencode({"returnUrl": return_url.replace("login_verifier=", "other=")}),
    }[pasted]
    sent = len(fake.requests)
    with pytest.raises(error) as caught:
        await _finish(login_http, config, login, address)
    assert type(caught.value) is error
    assert len(fake.requests) == sent


# Unexpected answers.


Hop = Callable[[web.Request | RecordedRequest], bool]
VERIFIERS = ("login_verifier", "consent_verifier")


def _at(path: str, verifier: str | None = None) -> Hop:
    """One hop: its path and, on the authorize request, which verifier it carries if any."""

    def matches(request: web.Request | RecordedRequest) -> bool:
        if request.path != path:
            return False
        carried = [key for key in VERIFIERS if key in request.query]
        return carried == ([] if verifier is None else [verifier])

    return matches


def _relocate(where: Hop, location: str) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.headers["Location"] = location

    return change


def _restatus(where: Hop, status: int) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.set_status(status)

    return change


def _rebody(where: Hop, body: bytes, content_type: str) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            assert isinstance(response, web.Response)
            response.body = body
            response.content_type = content_type

    return change


def _drop_cookie(where: Hop, name: str) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            del response.cookies[name]

    return change


def _refused(where: Hop) -> Tamper:
    """The token endpoint refuses the code, as it does an expired or spent one."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            assert isinstance(response, web.Response)
            response.set_status(400)
            response.body = json.dumps({"error": "invalid_grant"}).encode()
            response.content_type = "application/json"

    return change


def _no_location(where: Hop) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            del response.headers["Location"]

    return change


def _max_age(where: Hop, name: str, value: str) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.cookies[name]["max-age"] = value

    return change


def _reorigin(where: Hop, origin: str) -> Tamper:
    """Send the Location to another origin, keeping its path and query."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.headers["Location"] = _swap(response.headers["Location"], origin=origin)

    return change


def _second_location(where: Hop) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.headers.add("Location", response.headers["Location"])

    return change


def _no_max_age(where: Hop, name: str) -> Tamper:
    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.cookies[name]["max-age"] = ""

    return change


def _requery(where: Hop, **override: str) -> Tamper:
    """Change parameters of the Location's query."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            location = response.headers["Location"]
            parts = urlsplit(location)
            query = {**_query(location), **override}
            response.headers["Location"] = parts._replace(query=urlencode(query)).geturl()

    return change


def _twice(where: Hop, key: str) -> Tamper:
    """Repeat a parameter of the Location's query with the same value."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            location = response.headers["Location"]
            again = urlencode({key: _query(location)[key]})
            response.headers["Location"] = f"{location}&{again}"

    return change


def _repath(where: Hop, path: str) -> Tamper:
    """Send the Location to another path, keeping its origin and query."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            response.headers["Location"] = _swap(response.headers["Location"], path=path)

    return change


def _empty_cookie(where: Hop, name: str) -> Tamper:
    """Set the cookie with an empty value, keeping a valid Max-Age."""

    def change(request: web.Request, response: web.StreamResponse) -> None:
        if where(request):
            del response.cookies[name]
            response.headers.add("Set-Cookie", f"{name}=; Max-Age=63072000; Path=/oauth2")

    return change


def _https(base: str) -> str:
    """The same host and port, over https: only the scheme differs."""
    return "https://" + base.removeprefix("http://")


AUTHORIZE = _at("/oauth2/auth")
SESSION = _at("/api/web/v1/session")
PAGE = _at("/ui/login/coopdk-login")
CONFIG_JSON_AT = _at("/ui/config/config.json")
EMAIL_CALL = _at("/api/web/v1/session/auth-redirect")
RETURNED = _at("/oauth2/auth", "login_verifier")
CONSENT = _at("/identity/account/consent")
CONSENTED = _at("/oauth2/auth", "consent_verifier")
TOKEN = _at("/oauth2/token")
ELSEWHERE = "https://elsewhere.invalid/somewhere?login_challenge=made-up"


def _swap(
    address: str, /, *, origin: str | None = None, path: str | None = None, **params: str
) -> str:
    """The address with another origin, path or query parameters."""
    parts = urlsplit(address)
    if origin is not None:
        other = urlsplit(origin)
        parts = parts._replace(scheme=other.scheme, netloc=other.netloc)
    if path is not None:
        parts = parts._replace(path=path)
    if params:
        parts = parts._replace(query=urlencode({**_query(address), **params}))
    return parts.geturl()


def _inner(address: str, key: str, edit: Callable[[str], str]) -> str:
    """The address with the address in its parameter `key` edited."""
    return _swap(address, **{key: edit(_query(address)[key])})


def _bare(url: str) -> str:
    return url.partition("?")[0]


def _hand_off(edit: Callable[[str], str]) -> Callable[[str], str]:
    return lambda page: _inner(page, "redirect_url", edit)


def _browser_link(edit: Callable[[str], str]) -> Callable[[str], str]:
    return _hand_off(lambda hand_off: _inner(hand_off, "url", edit))


def _email_answer(edit: Callable[[str], str]) -> Callable[[str], Tamper]:
    """Edit the `redirectTo` of the email call's real answer, keeping its challenge."""

    def make(base: str) -> Tamper:
        def change(request: web.Request, response: web.StreamResponse) -> None:
            if EMAIL_CALL(request):
                assert isinstance(response, web.Response)
                assert isinstance(response.body, bytes)
                answer = json.loads(response.body)
                answer["redirectTo"] = edit(answer["redirectTo"])
                response.body = json.dumps(answer).encode()

        return change

    return make


@dataclass(frozen=True)
class StartCase:
    name: str
    last: Hop
    switch: Callable[[FakeCoop, str], None] | None = None
    tamper: Callable[[str], Tamper] | None = None


START_CASES = [
    StartCase("authorize_status", AUTHORIZE, tamper=lambda b: _restatus(AUTHORIZE, 200)),
    StartCase(
        "authorize_elsewhere",
        AUTHORIZE,
        tamper=lambda b: _relocate(AUTHORIZE, ELSEWHERE),
    ),
    StartCase(
        "authorize_other_path",
        AUTHORIZE,
        tamper=lambda b: _relocate(AUTHORIZE, f"{b}/api/web/v1/other?login_challenge=x"),
    ),
    StartCase(
        "authorize_no_challenge",
        AUTHORIZE,
        tamper=lambda b: _relocate(AUTHORIZE, f"{b}/api/web/v1/session"),
    ),
    StartCase(
        "authorize_other_scheme",
        AUTHORIZE,
        tamper=lambda b: _reorigin(AUTHORIZE, _https(b)),
    ),
    StartCase(
        "authorize_challenge_twice",
        AUTHORIZE,
        tamper=lambda b: _twice(AUTHORIZE, "login_challenge"),
    ),
    StartCase("session_status", SESSION, tamper=lambda b: _restatus(SESSION, 200)),
    StartCase(
        "session_challenge_twice",
        SESSION,
        tamper=lambda b: _twice(SESSION, "login_challenge"),
    ),
    StartCase(
        "session_elsewhere",
        SESSION,
        tamper=lambda b: _reorigin(SESSION, ELSEWHERE),
    ),
    StartCase(
        "session_two_locations",
        SESSION,
        tamper=lambda b: _second_location(SESSION),
    ),
    StartCase(
        "session_other_challenge",
        SESSION,
        tamper=lambda b: _requery(SESSION, login_challenge="made-up-other"),
    ),
    StartCase(
        "bot_check",
        PAGE,
        switch=lambda f, b: setattr(f, "login_bot_check", True),
    ),
    StartCase("page_status", PAGE, tamper=lambda b: _restatus(PAGE, 500)),
    StartCase(
        "config_status",
        CONFIG_JSON_AT,
        tamper=lambda b: _restatus(CONFIG_JSON_AT, 404),
    ),
    StartCase(
        "email_status_502",
        EMAIL_CALL,
        switch=lambda f, b: setattr(f, "login_email_status", 502),
    ),
    StartCase(
        "email_status_403",
        EMAIL_CALL,
        switch=lambda f, b: setattr(f, "login_email_status", 403),
    ),
    StartCase(
        "email_status_with_its_answer",
        EMAIL_CALL,
        tamper=lambda b: _restatus(EMAIL_CALL, 202),
    ),
    StartCase(
        "email_html",
        EMAIL_CALL,
        tamper=lambda b: _rebody(EMAIL_CALL, b"<!DOCTYPE html><html></html>", "text/html"),
    ),
    StartCase(
        "email_shape",
        EMAIL_CALL,
        switch=lambda f, b: setattr(f, "login_email_shape", {"next": "somewhere"}),
    ),
    StartCase(
        "email_not_a_dict",
        EMAIL_CALL,
        switch=lambda f, b: setattr(f, "login_email_shape", ["made-up"]),
    ),
    StartCase(
        "email_redirect_not_a_string",
        EMAIL_CALL,
        switch=lambda f, b: setattr(f, "login_email_shape", {"redirectTo": 5}),
    ),
    *[
        StartCase(name, EMAIL_CALL, tamper=_email_answer(edit))
        for name, edit in [
            ("mit_id_page_elsewhere", lambda r: _swap(r, origin=ELSEWHERE)),
            ("mit_id_page_other_path", lambda r: _swap(r, path="/ui/login/coopdk-login/other")),
            ("mit_id_page_no_hand_off", _bare),
            ("hand_off_elsewhere", _hand_off(lambda h: _swap(h, origin=ELSEWHERE))),
            ("hand_off_other_path", _hand_off(lambda h: _swap(h, path="/other"))),
            ("hand_off_no_link", _hand_off(_bare)),
            ("browser_link_elsewhere", _browser_link(lambda u: _swap(u, origin=ELSEWHERE))),
            ("browser_link_other_path", _browser_link(lambda u: _swap(u, path="/api/web/v1/x"))),
            (
                "browser_link_other_challenge",
                _browser_link(lambda u: _swap(u, login_challenge="made-up-other")),
            ),
            ("browser_link_no_challenge", _browser_link(_bare)),
        ]
    ],
]


@pytest.mark.parametrize("case", START_CASES, ids=[c.name for c in START_CASES])
async def test_an_unexpected_answer_while_starting_stops_the_login(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    tampers: list[Tamper],
    case: StartCase,
) -> None:
    if case.switch is not None:
        case.switch(fake, fake_base)
    if case.tamper is not None:
        tampers.append(case.tamper(fake_base))
    with pytest.raises(EmailLoginUnavailable) as caught:
        await _start(login_http, config, fake_base)
    assert type(caught.value) is EmailLoginUnavailable
    assert case.last(fake.requests[-1])


@dataclass(frozen=True)
class FinishCase:
    name: str
    last: Hop
    tamper: Callable[[str], Tamper]


FINISH_CASES = [
    FinishCase("returned_status", RETURNED, lambda b: _restatus(RETURNED, 200)),
    FinishCase("returned_elsewhere", RETURNED, lambda b: _reorigin(RETURNED, ELSEWHERE)),
    FinishCase(
        "returned_no_challenge",
        RETURNED,
        lambda b: _relocate(RETURNED, f"{b}/identity/account/consent"),
    ),
    FinishCase(
        "returned_challenge_twice",
        RETURNED,
        lambda b: _twice(RETURNED, "consent_challenge"),
    ),
    FinishCase(
        "empty_session_cookie",
        RETURNED,
        lambda b: _empty_cookie(RETURNED, SESSION_COOKIE),
    ),
    FinishCase(
        "no_session_cookie",
        RETURNED,
        lambda b: _drop_cookie(RETURNED, SESSION_COOKIE),
    ),
    FinishCase(
        "session_cookie_without_max_age",
        RETURNED,
        lambda b: _no_max_age(RETURNED, SESSION_COOKIE),
    ),
    FinishCase(
        "session_cookie_max_age_zero",
        RETURNED,
        lambda b: _max_age(RETURNED, SESSION_COOKIE, "0"),
    ),
    FinishCase(
        "consent_no_location",
        CONSENT,
        lambda b: _no_location(CONSENT),
    ),
    FinishCase("consent_status", CONSENT, lambda b: _restatus(CONSENT, 200)),
    FinishCase(
        "consent_elsewhere",
        CONSENT,
        lambda b: _reorigin(CONSENT, ELSEWHERE),
    ),
    FinishCase(
        "consent_other_path",
        CONSENT,
        lambda b: _repath(CONSENT, "/oauth2/other"),
    ),
    FinishCase(
        "consent_other_scheme",
        CONSENT,
        lambda b: _reorigin(CONSENT, _https(b)),
    ),
    FinishCase(
        "consent_verifier_twice",
        CONSENT,
        lambda b: _twice(CONSENT, "consent_verifier"),
    ),
    FinishCase(
        "consent_other_state",
        CONSENT,
        lambda b: _requery(CONSENT, state="OtherState12"),
    ),
    FinishCase(
        "consent_no_verifier",
        CONSENT,
        lambda b: _requery(CONSENT, consent_verifier=""),
    ),
    FinishCase("consented_status", CONSENTED, lambda b: _restatus(CONSENTED, 200)),
    FinishCase(
        "consented_elsewhere",
        CONSENTED,
        lambda b: _relocate(CONSENTED, ELSEWHERE),
    ),
    FinishCase(
        "consented_to_the_hand_off",
        CONSENTED,
        lambda b: _relocate(
            CONSENTED,
            "https://app.coop.dk/mitid-authentication?"
            + urlencode({"url": f"{LOGIN_PAGE_ORIGIN}/api/web/v1/Session?x=made-up"}),
        ),
    ),
    FinishCase(
        "consented_other_state",
        CONSENTED,
        lambda b: _requery(CONSENTED, state="OtherState12"),
    ),
    FinishCase(
        "consented_error",
        CONSENTED,
        lambda b: _requery(CONSENTED, error="access_denied"),
    ),
    FinishCase(
        "consented_no_code",
        CONSENTED,
        lambda b: _requery(CONSENTED, code=""),
    ),
    FinishCase(
        "code_refused",
        TOKEN,
        lambda b: _refused(TOKEN),
    ),
    FinishCase(
        "no_id_token",
        TOKEN,
        lambda b: _rebody(
            TOKEN,
            json.dumps(
                {"access_token": "fake-at-x", "refresh_token": "fake-rt-x", "expires_in": 60}
            ).encode(),
            "application/json",
        ),
    ),
    FinishCase(
        "empty_id_token",
        TOKEN,
        lambda b: _rebody(
            TOKEN,
            json.dumps(
                {
                    "access_token": "fake-at-x",
                    "refresh_token": "fake-rt-x",
                    "expires_in": 60,
                    "id_token": "",
                }
            ).encode(),
            "application/json",
        ),
    ),
]


@pytest.mark.parametrize("case", FINISH_CASES, ids=[c.name for c in FINISH_CASES])
async def test_an_unexpected_answer_while_finishing_stops_the_login(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    tampers: list[Tamper],
    case: FinishCase,
) -> None:
    login = await _start(login_http, config, fake_base)
    pasted = await _owner_approves(login.mitid_url)
    tampers.append(case.tamper(fake_base))
    with pytest.raises(EmailLoginUnavailable) as caught:
        await _finish(login_http, config, login, pasted)
    assert type(caught.value) is EmailLoginUnavailable
    assert case.last(fake.requests[-1])


async def test_a_spent_login_verifier_stops_the_login(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
) -> None:
    login = await _start(login_http, config, fake_base)
    pasted = await _owner_approves(login.mitid_url)
    await _finish(login_http, config, login, pasted)
    with pytest.raises(EmailLoginUnavailable):
        await _finish(login_http, config, login, pasted)
    last = fake.requests[-1]
    assert _hop(last) == ("GET", "/oauth2/auth")
    assert "login_verifier" in last.query


async def test_a_relative_location_is_followed(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    tampers: list[Tamper],
) -> None:
    def relative(request: web.Request, response: web.StreamResponse) -> None:
        if SESSION(request):
            location = urlsplit(response.headers["Location"])
            response.headers["Location"] = f"{location.path}?{location.query}"

    tampers.append(relative)
    login = await _start(login_http, config, fake_base)
    assert login.mitid_url.startswith(f"{fake_base}/api/web/v1/Session?")


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


async def test_an_unreachable_login_page_is_a_temporary_failure(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    tampers: list[Tamper],
) -> None:
    gone = f"http://127.0.0.1:{_closed_port()}"
    tampers.append(_relocate(AUTHORIZE, f"{gone}/api/web/v1/session?login_challenge=made-up"))
    with pytest.raises(TemporaryFailure) as caught:
        await start_email_login(login_http, config, INSTALLATION, EMAIL, login_page_origin=gone)
    assert type(caught.value) is TemporaryFailure
    assert "made-up" not in str(caught.value)


# Nothing secret in messages, logs or reprs.


async def test_no_message_or_log_line_carries_the_email_the_cookie_or_the_code(
    fake: FakeCoop,
    fake_base: str,
    config: RemoteConfiguration,
    login_http: aiohttp.ClientSession,
    tampers: list[Tamper],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    codes: list[str] = []

    def keep_code(request: web.Request, response: web.StreamResponse) -> None:
        if CONSENTED(request):
            codes.append(_query(response.headers["Location"])["code"])

    tampers.append(keep_code)
    login = await _start(login_http, config, fake_base)
    pasted = await _owner_approves(login.mitid_url)
    result = await _finish(login_http, config, login, pasted)
    tampers.append(_requery(CONSENTED, state="OtherState12"))
    again = await _start(login_http, config, fake_base)
    with pytest.raises(EmailLoginUnavailable) as caught:
        await _finish(login_http, config, again, await _owner_approves(again.mitid_url))

    secrets = [EMAIL, result.session_cookie, result.id_token, *codes]
    assert len(codes) == 2
    for secret in secrets:
        assert secret not in caplog.text
        assert secret not in str(caught.value)


def test_the_reprs_show_no_secret() -> None:
    request = LoginRequest(
        url="https://auth.example.test/oauth2/auth?state=StateMadeUp1",
        state="StateMadeUp1",
        nonce="made-up-nonce",
        code_verifier="made-up-code-verifier",
    )
    login = EmailLogin(
        request=request,
        mitid_url="https://idp.example.test/api/web/v1/Session?login_challenge=made-up-lc",
        login_page_origin="https://idp.example.test",
    )
    text = repr(login)
    for secret in ("StateMadeUp1", "made-up-nonce", "made-up-code-verifier", "made-up-lc"):
        assert secret not in text
    made_up = ("made-up-at", "made-up-rt", "made-up-id-token", "made-up-session")
    text = repr(_result(*made_up))
    for secret in made_up:
        assert secret not in text
    assert "2.0" in text


def _result(access: str, refresh: str, identity: str, cookie: str) -> EmailLoginResult:
    return EmailLoginResult(
        tokens=Tokens(access_token=access, refresh_token=refresh, expires_at=1.0),
        id_token=identity,
        session_cookie=cookie,
        session_expires_at=2.0,
    )


def test_the_results_are_frozen() -> None:
    result = _result("a", "r", "i", "s")
    other = "other"
    with pytest.raises(FrozenInstanceError):
        result.id_token = other  # type: ignore[misc]
