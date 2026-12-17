"""The email login: the login page's email step sent as the app's web view sends it.

Starting it sends the authorize request, loads the login page and sends the typed email or phone;
it answers with the MitID link the owner opens in their browser. Finishing it reads the address
the owner pastes after MitID, follows the login's return, its consent and its final redirect
without loading that redirect, and exchanges the code.

Every hop is sent without following redirects; each `Location` is checked before it is followed.
Any answer the login does not expect ends it at once with EmailLoginUnavailable, and nothing more
is sent. The client sends each request once. aiohttp itself may send a GET a second time, once,
when the connection fails before the answer arrives (its client.py resends idempotent requests,
never a POST); if Coop refuses a verifier sent twice, that answer ends the login like any other
it does not expect.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from urllib.parse import SplitResult, parse_qs, urlencode, urljoin, urlsplit

import aiohttp

from . import _http
from .config import RemoteConfiguration
from .errors import BadRedirectAddress, EmailLoginUnavailable, TemporaryFailure
from .login import (
    LOGIN_PAGE_ORIGIN,
    MITID_HAND_OFF_HOST,
    MITID_HAND_OFF_PATH,
    Code,
    LoginRequest,
    begin_login,
    exchange_code,
    one_value,
    read_final_redirect,
    read_hand_back,
)
from .tokens import Tokens, tokens_from_answer

__all__ = [
    "LOGIN_PAGE_ORIGIN",
    "EmailLogin",
    "EmailLoginResult",
    "finish_email_login",
    "start_email_login",
]

# The app's web view, as capture 1 showed it.
WEBVIEW_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; sdk_gphone64_arm64 Build/UE1A.230829.050; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/113.0.5672.136 Mobile Safari/537.36"
)
WEB_VIEW_APP = "dk.coop.coopplus"
SESSION_COOKIE = "oauth2_authentication_session"

# A page load: the authorize hops, the session hop, the login page and the consent page.
_NAVIGATE = {
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": WEBVIEW_USER_AGENT,
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,"
        "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"
    ),
    "Accept-Language": "da-DK",
    "X-Requested-With": WEB_VIEW_APP,
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-User": "?1",
    "Sec-Fetch-Dest": "document",
}
# The login page's script fetching its configuration, on a first load.
_CONFIG_JSON = {
    "User-Agent": WEBVIEW_USER_AGENT,
    "Accept": "*/*",
    "X-Requested-With": WEB_VIEW_APP,
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Accept-Language": "da-DK,da;q=0.9,en-US;q=0.8,en;q=0.7",
}

_SESSION_PATH = "/api/web/v1/session"
_LOGIN_PAGE_PATH = "/ui/login/coopdk-login"
_CONFIG_JSON_PATH = "/ui/config/config.json"
_EMAIL_PATH = "/api/web/v1/session/auth-redirect"
_MIT_ID_PATH = "/ui/login/coopdk-login/mit-id"
_BROWSER_PATH = "/api/web/v1/Session"
_CONSENT_PATH = "/identity/account/consent"


def _email_headers(login_page_origin: str) -> dict[str, str]:
    """The login page's email call; the capture shows no Referer on it."""
    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "da-DK",
        "User-Agent": WEBVIEW_USER_AGENT,
        "Content-Type": "application/json",
        "Origin": login_page_origin,
        "X-Requested-With": WEB_VIEW_APP,
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
    }


@dataclass(frozen=True)
class EmailLogin:
    """A started email login: `mitid_url` is the address the owner opens in their browser."""

    request: LoginRequest = field(repr=False)
    mitid_url: str = field(repr=False)
    login_page_origin: str = field(repr=False)


@dataclass(frozen=True)
class EmailLoginResult:
    """A finished email login.

    `session_cookie` is the value of Coop's `oauth2_authentication_session` cookie and
    `session_expires_at` its expiry, in seconds since the epoch; with `id_token` they are what a
    later login of the app's own kind needs. All three are secrets, like the tokens.
    """

    tokens: Tokens = field(repr=False)
    id_token: str = field(repr=False)
    session_cookie: str = field(repr=False)
    session_expires_at: float


@dataclass(frozen=True)
class _Answer:
    status: int
    url: str
    location: str | None
    cookies: SimpleCookie
    body: bytes


def _unavailable(step: str) -> EmailLoginUnavailable:
    # `step` is fixed text: answers and requests carry challenges, verifiers, codes, cookies and
    # the email, so no part of them goes into the message.
    return EmailLoginUnavailable(f"the email login stopped: {step} answered unexpectedly")


async def _send(
    http: aiohttp.ClientSession,
    method: str,
    url: str,
    headers: Mapping[str, str],
    step: str,
    data: str | None = None,
) -> _Answer:
    try:
        async with http.request(
            method,
            url,
            headers=dict(headers),
            data=data,
            allow_redirects=False,
            timeout=_http.TIMEOUT,
        ) as response:
            body = await _http.read_capped(response)
            locations = response.headers.getall("Location", [])
            if len(locations) > 1:
                raise _unavailable(step)
            return _Answer(
                status=response.status,
                url=url,
                location=locations[0] if locations else None,
                cookies=response.cookies,
                body=body,
            )
    except _http.TRANSPORT_ERRORS as err:
        raise TemporaryFailure(
            f"could not reach Coop's login ({step}): {type(err).__name__}"
        ) from None


def _redirect(answer: _Answer, statuses: tuple[int, ...], step: str) -> SplitResult:
    """The answer's `Location`, resolved against the request, if the status is a redirect."""
    # The destination checks guard: a missing Location resolves to the request's own address.
    if answer.status not in statuses or answer.location is None:
        raise _unavailable(step)
    return urlsplit(urljoin(answer.url, answer.location))


def _at(found: SplitResult, origin: str, path: str) -> bool:
    expected = urlsplit(origin)
    return (found.scheme, found.netloc, found.path) == (expected.scheme, expected.netloc, path)


def _param(found: SplitResult, key: str, step: str) -> str:
    """The one value of `key` in the address's query."""
    value = one_value(parse_qs(found.query, keep_blank_values=True), key)
    if value is None:
        raise _unavailable(step)
    return value


async def start_email_login(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    installation_id: str,
    email_or_phone: str,
    *,
    login_page_origin: str = LOGIN_PAGE_ORIGIN,
) -> EmailLogin:
    """Start a login by email or phone; the answer holds the MitID link for the owner.

    `http` is a session of this login's own, whose cookie jar nobody else uses: the caller makes
    it, passes the same one to `finish_email_login`, and closes it when the login ends, finished
    or not. Never the caller's shared session: Coop's login cookies must not land there.

    Raises ValueError for an empty email or phone, before anything is sent;
    EmailLoginUnavailable for an answer the login does not expect; TemporaryFailure when Coop
    cannot be reached.
    """
    typed = email_or_phone.strip()
    if not typed:
        raise ValueError("the email or phone is empty")
    request = begin_login(config, installation_id)

    step = "the authorize request"
    answer = await _send(http, "GET", request.url, _NAVIGATE, step)
    found = _redirect(answer, (302,), step)
    if not _at(found, login_page_origin, _SESSION_PATH):
        raise _unavailable(step)
    challenge = _param(found, "login_challenge", step)

    step = "the login session"
    answer = await _send(http, "GET", found.geturl(), _NAVIGATE, step)
    found = _redirect(answer, (302,), step)
    if (
        not _at(found, login_page_origin, _LOGIN_PAGE_PATH)
        or _param(found, "login_challenge", step) != challenge
    ):
        raise _unavailable(step)

    # The web view loads the page and its configuration; nothing in them is used.
    step = "the login page"
    answer = await _send(http, "GET", found.geturl(), _NAVIGATE, step)
    if answer.status != 200:
        raise _unavailable(step)
    step = "the login page's configuration"
    answer = await _send(http, "GET", login_page_origin + _CONFIG_JSON_PATH, _CONFIG_JSON, step)
    if answer.status != 200:
        raise _unavailable(step)

    step = "the email step"
    body = json.dumps(
        {"memberId": None, "emailOrPhone": typed, "hasLoginHint": False}, separators=(",", ":")
    )
    url = f"{login_page_origin}{_EMAIL_PATH}?{urlencode({'login_challenge': challenge})}"
    answer = await _send(http, "POST", url, _email_headers(login_page_origin), step, data=body)
    if answer.status != 200:
        raise _unavailable(step)
    mitid_url = _mitid_url(answer.body, login_page_origin, challenge, step)
    return EmailLogin(request=request, mitid_url=mitid_url, login_page_origin=login_page_origin)


def _mitid_url(body: bytes, login_page_origin: str, challenge: str, step: str) -> str:
    """The address the owner opens, from the email call's answer, if it is this login's."""
    try:
        parsed = json.loads(body)
    except ValueError:
        # An HTML page where JSON is expected: a bot check's or an error page.
        raise _unavailable(step) from None
    redirect_to = parsed.get("redirectTo") if isinstance(parsed, dict) else None
    if not isinstance(redirect_to, str):
        raise _unavailable(step)
    mit_id = urlsplit(redirect_to)
    if not _at(mit_id, login_page_origin, _MIT_ID_PATH):
        raise _unavailable(step)
    hand_off = urlsplit(_param(mit_id, "redirect_url", step))
    if (hand_off.scheme, hand_off.netloc, hand_off.path) != (
        "https",
        MITID_HAND_OFF_HOST,
        MITID_HAND_OFF_PATH,
    ):
        raise _unavailable(step)
    browser = urlsplit(_param(hand_off, "url", step))
    if (
        not _at(browser, login_page_origin, _BROWSER_PATH)
        or _param(browser, "login_challenge", step) != challenge
    ):
        raise _unavailable(step)
    return browser.geturl()


async def finish_email_login(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    email_login: EmailLogin,
    pasted_address: str,
    *,
    now: Callable[[], float] = time.time,
) -> EmailLoginResult:
    """Finish the login with the address the owner pasted after MitID.

    `http` is the login's own session that started it. The pasted address must be this login's
    hand-back after MitID; anything else is BadRedirectAddress (EarlierLoginAddress for an
    earlier login's), and nothing is sent: BadRedirectAddress from here always means that. Then
    EmailLoginUnavailable for an answer the login does not expect, a refused code included;
    TemporaryFailure when Coop cannot be reached or the code exchange fails.
    """
    request = email_login.request
    origin = email_login.login_page_origin
    return_url = read_hand_back(config, request, pasted_address, origin)

    step = "the return from MitID"
    answer = await _send(http, "GET", return_url, _NAVIGATE, step)
    found = _redirect(answer, (302,), step)
    if not _at(found, origin, _CONSENT_PATH):
        raise _unavailable(step)
    _param(found, "consent_challenge", step)
    session_cookie, session_expires_at = _session_cookie(answer.cookies, now(), step)

    step = "the consent step"
    answer = await _send(http, "GET", found.geturl(), _NAVIGATE, step)
    found = _redirect(answer, (302,), step)
    authorize = urlsplit(config.authorization_endpoint)
    if (found.scheme, found.netloc, found.path) != (
        authorize.scheme,
        authorize.netloc,
        authorize.path,
    ) or _param(found, "state", step) != request.state:
        raise _unavailable(step)
    _param(found, "consent_verifier", step)

    step = "the consented authorize request"
    answer = await _send(http, "GET", found.geturl(), _NAVIGATE, step)
    found = _redirect(answer, (302, 303), step)
    code = _code(config, request, found, step)

    # The app's code exchange carries no cookie; the session cookie is already read.
    http.cookie_jar.clear()
    try:
        token_answer = await exchange_code(http, config, request, code)
    except BadRedirectAddress:
        # The code was sent and refused: no paste can finish this attempt any more.
        raise _unavailable("the code exchange") from None
    tokens = tokens_from_answer(token_answer, now())
    id_token = token_answer.get("id_token") if isinstance(token_answer, dict) else None
    if not isinstance(id_token, str) or not id_token:
        # The tokens were minted but are dropped: nothing is stored, and the code is not sent
        # again.
        raise _unavailable("the code exchange")
    return EmailLoginResult(
        tokens=tokens,
        id_token=id_token,
        session_cookie=session_cookie,
        session_expires_at=session_expires_at,
    )


def _session_cookie(cookies: SimpleCookie, now: float, step: str) -> tuple[str, float]:
    """The session cookie this answer sets, and its expiry from its Max-Age."""
    morsel = cookies.get(SESSION_COOKIE)
    if morsel is None or not morsel.value:
        raise _unavailable(step)
    max_age = morsel["max-age"]
    if not isinstance(max_age, str) or not max_age.isdigit() or int(max_age) <= 0:
        raise _unavailable(step)
    return morsel.value, now + int(max_age)


def _code(
    config: RemoteConfiguration, request: LoginRequest, found: SplitResult, step: str
) -> Code:
    """The code in the final redirect, which is never loaded; its state must be this login's."""
    try:
        return read_final_redirect(config, request, found.geturl())
    except BadRedirectAddress:
        # Coop's own answer, not the owner's paste: the login cannot go on.
        raise _unavailable(step) from None
