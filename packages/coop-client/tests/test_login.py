"""The login link, reading the address the owner pastes back, and the code exchange.

Every address here is made up; the hosts are the public ones the login passes through.
"""

import base64
import hashlib
import inspect
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp
import pytest
from coop_client.config import RemoteConfiguration
from coop_client.errors import BadRedirectAddress, EarlierLoginAddress, TemporaryFailure
from coop_client.login import (
    LOGIN_PAGE_HOST,
    Code,
    LoginRequest,
    OpenNext,
    begin_login,
    finish_login,
    new_installation_id,
    one_value,
    read_final_redirect,
    read_pasted_address,
)
from coop_client.tokens import Tokens
from fake_coop import FakeCoop

pytest_plugins = ["client_fixtures"]

AUTHORIZE = "https://auth.example.test/oauth2/auth"
REDIRECT = "https://mobile-app/auth-redirect"
CONFIG = RemoteConfiguration(
    authorization_endpoint=AUTHORIZE,
    token_endpoint="https://auth.example.test/oauth2/" + "token",
    client_id="mobile-app",
    redirect_uri=REDIRECT,
    shopping_list_base_url="https://api.example.test/shopping-list/mobile-app/",
    receipts_base_url="https://api.example.test/receipt-integration/coopdk/mobile-app/",
)
INSTALLATION = "AbCdEfGhIjKlMnOpQrStUv"


def _query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


@pytest.fixture
def login() -> LoginRequest:
    return begin_login(CONFIG, INSTALLATION)


# The login link.


def test_the_link_is_the_authorize_endpoint(login: LoginRequest) -> None:
    parts = urlsplit(login.url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE


def test_the_link_carries_the_app_s_parameters(login: LoginRequest) -> None:
    q = _query(login.url)
    assert all(len(v) == 1 for v in q.values())
    single = {k: v[0] for k, v in q.items()}
    assert single["response_type"] == "code"
    assert single["scope"] == CONFIG.scope
    assert single["audience"] == " ".join(CONFIG.audiences)
    assert single["client_id"] == "mobile-app"
    assert single["redirect_uri"] == REDIRECT
    assert single["hideHeader"] == "true"
    assert single["app_installation_id"] == INSTALLATION
    assert single["state"] == login.state
    assert len(login.state) == 12
    assert login.state.isalnum()
    assert single["nonce"] == login.nonce
    assert single["code_challenge_method"] == "S256"
    assert set(single) == {
        "response_type",
        "scope",
        "audience",
        "client_id",
        "redirect_uri",
        "state",
        "nonce",
        "code_challenge",
        "code_challenge_method",
        "app_installation_id",
        "hideHeader",
    }


def test_the_challenge_is_s256_of_the_verifier(login: LoginRequest) -> None:
    digest = hashlib.sha256(login.code_verifier.encode("ascii")).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    assert _query(login.url)["code_challenge"] == [expected]
    assert 43 <= len(login.code_verifier) <= 128


def test_two_logins_share_nothing() -> None:
    a, b = begin_login(CONFIG, INSTALLATION), begin_login(CONFIG, INSTALLATION)
    assert a.state != b.state
    assert a.nonce != b.nonce
    assert a.code_verifier != b.code_verifier


def test_the_installation_id_is_22_letters_and_digits() -> None:
    first, second = new_installation_id(), new_installation_id()
    assert len(first) == 22
    assert first.isascii()
    assert first.isalnum()
    assert first != second


def test_the_login_s_repr_hides_its_secrets(login: LoginRequest) -> None:
    text = repr(login)
    assert login.state not in text
    assert login.code_verifier not in text
    assert login.nonce not in text


# Reading the pasted address.


def _login_page_url() -> str:
    return f"https://{LOGIN_PAGE_HOST}/api/web/v1/Session?" + urlencode({"x": "made-up"})


def _mitid_hand_off(target: str) -> str:
    return "https://app.coop.dk/mitid-authentication?" + urlencode({"url": target})


def _return_url(login: LoginRequest, base: str = AUTHORIZE, **override: str) -> str:
    params = {
        "client_id": "mobile-app",
        "redirect_uri": REDIRECT,
        "state": login.state,
        "login_verifier": "made-up-verifier",
        "response_type": "code",
    }
    params.update(override)
    return base + "?" + urlencode(params)


def _hand_back(return_url: str) -> str:
    return "coop-member://callback/mitid-result?" + urlencode({"returnUrl": return_url})


def _confirmation_page(inner: str) -> str:
    return f"https://{LOGIN_PAGE_HOST}/ui/login/coopdk-login/deep-link-confirmation?" + urlencode(
        {"redirect_url": inner}
    )


def _final(state: str, code: str = "made-up-code") -> str:
    return REDIRECT + "?" + urlencode({"code": code, "scope": "openid", "state": state})


def test_the_mitid_hand_off_opens_its_url(login: LoginRequest) -> None:
    target = _login_page_url()
    assert read_pasted_address(CONFIG, login, _mitid_hand_off(target)) == OpenNext(target)


def test_the_login_page_that_links_to_the_hand_off(login: LoginRequest) -> None:
    target = _login_page_url()
    page = f"https://{LOGIN_PAGE_HOST}/ui/login/coopdk-login/mit-id?" + urlencode(
        {"redirect_url": _mitid_hand_off(target)}
    )
    assert read_pasted_address(CONFIG, login, page) == OpenNext(target)


def test_the_confirmation_page_opens_the_return_url(login: LoginRequest) -> None:
    ret = _return_url(login)
    pasted = _confirmation_page(_hand_back(ret))
    assert read_pasted_address(CONFIG, login, pasted) == OpenNext(ret)


def test_the_app_link_itself_opens_the_return_url(login: LoginRequest) -> None:
    ret = _return_url(login)
    assert read_pasted_address(CONFIG, login, _hand_back(ret)) == OpenNext(ret)


def test_the_final_address_gives_the_code(login: LoginRequest) -> None:
    assert read_pasted_address(CONFIG, login, _final(login.state)) == Code("made-up-code")


def test_surrounding_whitespace_is_ignored(login: LoginRequest) -> None:
    pasted = "  \n" + _final(login.state) + " \t\n"
    assert read_pasted_address(CONFIG, login, pasted) == Code("made-up-code")


@pytest.mark.parametrize(
    "pasted",
    [
        "",
        "not an address",
        "https://example.test/somewhere?code=x",
        "https://mobile-app/elsewhere?code=x",
        "http://mobile-app/auth-redirect?code=x",
        f"https://{LOGIN_PAGE_HOST}/ui/login/coopdk-login/mit-id",
        "coop-member://callback/other",
    ],
)
def test_anything_else_is_a_bad_address(login: LoginRequest, pasted: str) -> None:
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, pasted)


def test_an_error_parameter_is_a_bad_address(login: LoginRequest) -> None:
    pasted = REDIRECT + "?" + urlencode({"error": "access_denied", "state": login.state})
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, pasted)


def test_a_final_address_with_an_error_and_a_code_is_a_bad_address(login: LoginRequest) -> None:
    pasted = _final(login.state) + "&error=access_denied"
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, pasted)


@pytest.mark.parametrize(
    "pasted_for",
    [
        lambda login: _final("OtherStateXYZ"),
        lambda login: REDIRECT + "?" + urlencode({"state": login.state}),
        lambda login: _final(login.state) + "&state=" + login.state,
        lambda login: _final(login.state) + "&code=second",
    ],
    ids=["state-mismatch", "no-code", "two-states", "two-codes"],
)
def test_a_final_address_that_is_not_this_login_s(login: LoginRequest, pasted_for: object) -> None:
    assert callable(pasted_for)
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, pasted_for(login))


@pytest.mark.parametrize(
    "target",
    [
        "https://elsewhere.example.test/api/web/v1/Session",
        f"http://{LOGIN_PAGE_HOST}/api/web/v1/Session",
        "",
    ],
    ids=["other-host", "plain-http", "missing"],
)
def test_a_hand_off_to_another_host_is_a_bad_address(login: LoginRequest, target: str) -> None:
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, _mitid_hand_off(target))


@pytest.mark.parametrize(
    "override",
    [
        {"base": "https://elsewhere.example.test/oauth2/auth"},
        {"base": "https://auth.example.test/oauth2/other"},
        {"client_id": "another-client"},
        {"redirect_uri": "https://elsewhere.example.test/cb"},
        {"state": "OtherStateXYZ"},
        {"login_verifier": ""},
    ],
    ids=["other-host", "other-path", "client-id", "redirect-uri", "state", "no-verifier"],
)
def test_a_hand_back_that_is_not_this_login_s(
    login: LoginRequest, override: dict[str, str]
) -> None:
    ret = _return_url(login, **override)
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, _hand_back(ret))
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, _confirmation_page(_hand_back(ret)))


def test_a_login_page_wrapping_a_login_page_is_a_bad_address(login: LoginRequest) -> None:
    inner = _confirmation_page(_hand_back(_return_url(login)))
    with pytest.raises(BadRedirectAddress):
        read_pasted_address(CONFIG, login, _confirmation_page(inner))


@pytest.mark.parametrize(
    "pasted_for",
    [
        lambda login: _final("OtherStateXYZ"),
        lambda login: _hand_back(_return_url(login, state="OtherStateXYZ")),
    ],
    ids=["final-address", "hand-back"],
)
def test_another_single_state_is_an_earlier_login_s_address(
    login: LoginRequest, pasted_for: object
) -> None:
    assert callable(pasted_for)
    with pytest.raises(EarlierLoginAddress):
        read_pasted_address(CONFIG, login, pasted_for(login))


@pytest.mark.parametrize(
    "pasted_for",
    [
        lambda login: _final(login.state) + "&state=" + login.state,
        lambda login: REDIRECT + "?" + urlencode({"code": "made-up-code"}),
        lambda login: _hand_back(_return_url(login, client_id="another-client")),
    ],
    ids=["two-states", "no-state", "hand-back-client-id"],
)
def test_a_malformed_address_is_not_called_an_earlier_login_s(
    login: LoginRequest, pasted_for: object
) -> None:
    assert callable(pasted_for)
    with pytest.raises(BadRedirectAddress) as caught:
        read_pasted_address(CONFIG, login, pasted_for(login))
    assert not isinstance(caught.value, EarlierLoginAddress)


@pytest.mark.parametrize(
    ("pasted_for", "reason"),
    [
        (lambda login: _final(login.state).removeprefix("https://"), "no scheme"),
        (lambda login: _final(login.state).replace("auth-redirect?", "auth-redirect/?"), "path"),
        (lambda login: _final(login.state).replace("?", "#"), "after a #"),
        (lambda login: _final(login.state).replace("https://", "http://"), "another scheme"),
    ],
    ids=["no-scheme", "trailing-slash", "fragment", "plain-http"],
)
def test_a_near_miss_names_how_it_differs_and_nothing_of_the_address(
    login: LoginRequest, pasted_for: object, reason: str
) -> None:
    assert callable(pasted_for)
    pasted = pasted_for(login)
    with pytest.raises(BadRedirectAddress) as caught:
        read_pasted_address(CONFIG, login, pasted)
    assert reason in str(caught.value)
    assert login.state not in str(caught.value)


# The login's final redirect, as Coop answers it.


def test_the_final_redirect_gives_the_code(login: LoginRequest) -> None:
    assert read_final_redirect(CONFIG, login, _final(login.state)) == Code("made-up-code")


@pytest.mark.parametrize(
    "address_for",
    [
        lambda login: _mitid_hand_off(_login_page_url()),
        lambda login: _hand_back(_return_url(login)),
        lambda login: _confirmation_page(_final(login.state)),
        lambda login: "https://example.test/somewhere?code=x",
    ],
    ids=["hand-off", "hand-back", "login-page-wrapping-the-end", "elsewhere"],
)
def test_a_final_redirect_that_is_not_the_login_s_end_is_a_bad_address(
    login: LoginRequest, address_for: object
) -> None:
    assert callable(address_for)
    with pytest.raises(BadRedirectAddress) as caught:
        read_final_redirect(CONFIG, login, address_for(login))
    assert type(caught.value) is BadRedirectAddress


def test_a_pasted_login_page_wrapping_the_end_gives_the_code(login: LoginRequest) -> None:
    # The same address read_final_redirect refuses: only a paste is unwrapped.
    pasted = _confirmation_page(_final(login.state))
    assert read_pasted_address(CONFIG, login, pasted) == Code("made-up-code")


@pytest.mark.parametrize(
    ("query", "value"),
    [
        ({"k": ["v"]}, "v"),
        ({"k": ["v", "v"]}, None),
        ({"k": [""]}, None),
        ({}, None),
    ],
    ids=["once", "twice", "empty", "missing"],
)
def test_one_value_is_a_parameter_that_appears_once_and_is_not_empty(
    query: dict[str, list[str]], value: str | None
) -> None:
    assert one_value(query, "k") == value


def test_reading_sends_nothing() -> None:
    assert not inspect.iscoroutinefunction(read_pasted_address)
    assert "http" not in inspect.signature(read_pasted_address).parameters


def test_the_error_never_carries_the_pasted_address(login: LoginRequest) -> None:
    pasted = _final("WrongState99", code="secret-made-up-code")
    with pytest.raises(BadRedirectAddress) as caught:
        read_pasted_address(CONFIG, login, pasted)
    assert "secret-made-up-code" not in str(caught.value)
    assert "WrongState99" not in str(caught.value)


# The code exchange, against the fake.


async def _code_from_fake(
    http: aiohttp.ClientSession, config: RemoteConfiguration, login: LoginRequest
) -> Code:
    async with http.get(login.url, allow_redirects=False) as response:
        location = response.headers["Location"]
    result = read_pasted_address(config, login, location)
    assert isinstance(result, Code)
    return result


async def test_finish_login_exchanges_the_code(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    login = begin_login(config, INSTALLATION)
    code = await _code_from_fake(http, config, login)
    fake.requests.clear()
    tokens = await finish_login(http, config, login, code, now=lambda: 1000.0)
    assert isinstance(tokens, Tokens)
    assert tokens.expires_at == 1000.0 + 604799
    assert tokens.access_token.startswith("fake-at-")
    assert tokens.refresh_token.startswith("fake-rt-")
    (sent,) = fake.requests
    assert sent.method == "POST"
    assert sent.path == "/oauth2/token"
    assert sent.form == {
        "grant_type": "authorization_code",
        "code": code.code,
        "client_id": "mobile-app",
        "code_verifier": login.code_verifier,
        "redirect_uri": REDIRECT,
    }
    assert "Authorization" not in sent.headers
    assert sent.headers["User-Agent"].startswith("Dalvik/")


async def test_a_refused_code_is_a_bad_address(
    http: aiohttp.ClientSession, config: RemoteConfiguration
) -> None:
    login = begin_login(config, INSTALLATION)
    with pytest.raises(BadRedirectAddress):
        await finish_login(http, config, login, Code("never-issued"))


async def test_a_spent_code_is_a_bad_address(
    http: aiohttp.ClientSession, config: RemoteConfiguration
) -> None:
    login = begin_login(config, INSTALLATION)
    code = await _code_from_fake(http, config, login)
    await finish_login(http, config, login, code)
    with pytest.raises(BadRedirectAddress):
        await finish_login(http, config, login, code)


@pytest.mark.parametrize("status", [500, 502, 503, 429])
async def test_a_server_failure_is_temporary(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop, status: int
) -> None:
    login = begin_login(config, INSTALLATION)
    code = await _code_from_fake(http, config, login)
    fake.fail_with = status
    with pytest.raises(TemporaryFailure):
        await finish_login(http, config, login, code)


async def test_an_answer_without_tokens_is_temporary(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    login = begin_login(config, INSTALLATION)
    code = await _code_from_fake(http, config, login)
    fake.omit_refresh_token = True
    with pytest.raises(TemporaryFailure):
        await finish_login(http, config, login, code)


def test_the_code_s_repr_hides_it() -> None:
    assert "made-up-code" not in repr(Code("made-up-code"))
