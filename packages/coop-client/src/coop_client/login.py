"""The Coop login from a browser: the link to open, the addresses the owner pastes back, and the
code exchange.

The login hands back to the app twice, through addresses a desktop browser cannot open. The owner
pastes the address the browser stopped at; `read_pasted_address` answers with the next address to
open in the same browser, or with the code. It never sends anything.
"""

from __future__ import annotations

import hashlib
import secrets
import string
import time
from base64 import urlsafe_b64encode
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import SplitResult, parse_qs, urlencode, urlsplit

import aiohttp

from . import _http
from .config import RemoteConfiguration
from .errors import BadRedirectAddress, EarlierLoginAddress, TemporaryFailure
from .tokens import Tokens, tokens_from_answer

# The host of Coop's login pages, where the authorize request sends the browser, and the address
# the login page hands MitID through. Neither is in the remote configuration.
LOGIN_PAGE_HOST = "idp.coopdk.lobyco.net"
LOGIN_PAGE_ORIGIN = f"https://{LOGIN_PAGE_HOST}"
MITID_HAND_OFF_HOST = "app.coop.dk"
MITID_HAND_OFF_PATH = "/mitid-authentication"
APP_SCHEME = "coop-member"

_ALNUM = string.ascii_letters + string.digits
_UNRESERVED = _ALNUM + "-._~"


def _random(alphabet: str, length: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def new_installation_id() -> str:
    """A new installation id: 22 random letters and digits, made once at setup."""
    return _random(_ALNUM, 22)


@dataclass(frozen=True)
class LoginRequest:
    """One login attempt: the `url` to open, and what is needed to finish it."""

    url: str = field(repr=False)
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    code_verifier: str = field(repr=False)


@dataclass(frozen=True)
class OpenNext:
    """Open this address next, in the same browser."""

    url: str = field(repr=False)


@dataclass(frozen=True)
class Code:
    """The login's authorization code, read from the final address."""

    code: str = field(repr=False)


def begin_login(config: RemoteConfiguration, installation_id: str) -> LoginRequest:
    """The authorize link, with the parameters the app sends, S256 PKCE, a new state and nonce."""
    state = _random(_ALNUM, 12)
    nonce = _random(_UNRESERVED, 32)
    verifier = _random(_UNRESERVED, 64)
    challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
    params = {
        "response_type": "code",
        "scope": config.scope,
        "audience": " ".join(config.audiences),
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge.rstrip(b"=").decode("ascii"),
        "code_challenge_method": "S256",
        "app_installation_id": installation_id,
        "hideHeader": "true",
    }
    url = f"{config.authorization_endpoint}?{urlencode(params)}"
    return LoginRequest(url=url, state=state, nonce=nonce, code_verifier=verifier)


def one_value(query: dict[str, list[str]], key: str) -> str | None:
    """The parameter's value if it appears exactly once and is not empty."""
    values = query.get(key)
    if values is None or len(values) != 1 or not values[0]:
        return None
    return values[0]


def _bad(reason: str) -> BadRedirectAddress:
    # The reason is fixed text: the pasted address carries a code and a state, so no part of it
    # goes into the message.
    return BadRedirectAddress(reason)


# Which address `_read` recognised: the login's end, the MitID hand-off, or the hand-back after
# MitID.
_Kind = Literal["end", "hand_off", "hand_back"]


def read_pasted_address(
    config: RemoteConfiguration, login: LoginRequest, pasted_address: str
) -> OpenNext | Code:
    """What to do with an address the owner pasted from the browser."""
    return _read(config, login, pasted_address.strip(), unwrap=True)[1]


def read_hand_back(
    config: RemoteConfiguration,
    login: LoginRequest,
    pasted_address: str,
    login_page_origin: str = LOGIN_PAGE_ORIGIN,
) -> str:
    """The return address in the hand-back after MitID, if the pasted address is one of this
    login's: the deep-link confirmation page's address, or the app link it wraps.

    Any other address is BadRedirectAddress, as in `read_pasted_address`. It never sends anything.
    """
    kind, found = _read(
        config, login, pasted_address.strip(), unwrap=True, login_page_origin=login_page_origin
    )
    if kind != "hand_back" or not isinstance(found, OpenNext):
        raise _bad("this address does not end the MitID step; paste where the browser stopped")
    return found.url


def read_final_redirect(config: RemoteConfiguration, login: LoginRequest, address: str) -> Code:
    """The code in the login's final redirect, as Coop answered it, if it is this login's end.

    Unlike a pasted address, a login page that links on is not followed: only the end itself
    gives the code. Any other address is BadRedirectAddress. It never sends anything.
    """
    _, found = _read(config, login, address, unwrap=False)
    if not isinstance(found, Code):
        raise _bad("this address is not the login's end")
    return found


def _read(
    config: RemoteConfiguration,
    login: LoginRequest,
    address: str,
    *,
    unwrap: bool,
    login_page_origin: str = LOGIN_PAGE_ORIGIN,
) -> tuple[_Kind, OpenNext | Code]:
    login_page = urlsplit(login_page_origin)
    parts = urlsplit(address)
    query = parse_qs(parts.query, keep_blank_values=True)
    redirect = urlsplit(config.redirect_uri)

    if (parts.scheme, parts.netloc, parts.path) == (
        redirect.scheme,
        redirect.netloc,
        redirect.path,
    ):
        if "error" in query:
            raise _bad("the login ended with an error; start again")
        if not parts.query and "code=" in parts.fragment:
            raise _bad("the address carries its code after a #, not after a ?")
        _check_state(one_value(query, "state"), login, "the address")
        code = one_value(query, "code")
        if code is None:
            raise _bad("the address carries no code")
        return "end", Code(code)

    if (parts.scheme, parts.netloc, parts.path) == (
        "https",
        MITID_HAND_OFF_HOST,
        MITID_HAND_OFF_PATH,
    ):
        target = one_value(query, "url") or ""
        found = urlsplit(target)
        if (found.scheme, found.netloc) != (login_page.scheme, login_page.netloc):
            raise _bad("the MitID hand-off points somewhere unexpected")
        return "hand_off", OpenNext(target)

    if (parts.scheme, parts.netloc, parts.path) == (APP_SCHEME, "callback", "/mitid-result"):
        return "hand_back", OpenNext(
            _checked_return_url(config, login, one_value(query, "returnUrl") or "")
        )

    if unwrap and (parts.scheme, parts.netloc) == (login_page.scheme, login_page.netloc):
        # A login page that links on to one of the hand-backs above: follow what it hands on.
        inner = one_value(query, "redirect_url")
        if inner is not None:
            return _read(config, login, inner, unwrap=False, login_page_origin=login_page_origin)

    raise _bad(_why_not_a_login_address(parts, redirect))


def _why_not_a_login_address(parts: SplitResult, redirect: SplitResult) -> str:
    """Fixed text that says how an address differs from the login's end, for the log."""
    if not parts.scheme:
        return "the address has no scheme; it must start with https://"
    if parts.netloc == redirect.netloc and parts.path != redirect.path:
        return "the address has the login end's host but another path"
    if parts.netloc == redirect.netloc:
        return "the address has the login end's host but another scheme"
    return "this is not an address of the login"


def _check_state(state: str | None, login: LoginRequest, what: str) -> None:
    """A single state that is not this login's is an earlier login's; `what` is fixed text."""
    if state is None:
        raise _bad(f"{what} carries no single state")
    if state != login.state:
        raise EarlierLoginAddress(f"{what} is from an earlier login, not this one; start again")


def _checked_return_url(config: RemoteConfiguration, login: LoginRequest, url: str) -> str:
    """The hand-back's return address, if it is this login's own authorize request."""
    found = urlsplit(url)
    authorize = urlsplit(config.authorization_endpoint)
    if (found.scheme, found.netloc, found.path) != (
        authorize.scheme,
        authorize.netloc,
        authorize.path,
    ):
        raise _bad("the hand-back does not return to the login")
    query = parse_qs(found.query, keep_blank_values=True)
    if (
        one_value(query, "client_id") != config.client_id
        or one_value(query, "redirect_uri") != config.redirect_uri
    ):
        raise _bad("the hand-back is not this login's; start again")
    _check_state(one_value(query, "state"), login, "the hand-back")
    if one_value(query, "login_verifier") is None:
        raise _bad("the hand-back carries no login verifier")
    return url


async def finish_login(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    login: LoginRequest,
    code: Code,
    *,
    now: Callable[[], float] = time.time,
) -> Tokens:
    """Exchange the code for the session's tokens."""
    return tokens_from_answer(await exchange_code(http, config, login, code), now())


async def exchange_code(
    http: aiohttp.ClientSession, config: RemoteConfiguration, login: LoginRequest, code: Code
) -> object:
    """Exchange the code; the token endpoint's 200 answer, not yet read."""
    form = {
        "grant_type": "authorization_code",
        "code": code.code,
        "client_id": config.client_id,
        "code_verifier": login.code_verifier,
        "redirect_uri": config.redirect_uri,
    }
    status, answer = await _http.post_form(http, config.token_endpoint, form)
    if status == 200:
        return answer
    if status == 400 and isinstance(answer, dict) and answer.get("error") == "invalid_grant":
        raise _bad("Coop refused the code; it may have expired. Start again")
    raise TemporaryFailure(f"the code exchange answered {status}")
