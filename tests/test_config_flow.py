"""Setup: the email login and its fallback, the paste-back login, against the fake Coop; the list
choice, re-authentication, and the MCP token and the receipt interval in the options."""

import hashlib
import logging
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import aiohttp
import probatio
import pytest
from coop_helpers import logged_in
from fake_coop import (
    CLIENT_ID,
    LIST_PATH,
    RECEIPT_PATH,
    REDIRECT_URI,
    FakeCoop,
    FakeItem,
    FakeList,
)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.util import ssl as ssl_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coop_dk import config_flow, const
from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_EMAIL_OR_PHONE,
    CONF_EXPIRES_AT,
    CONF_ID_TOKEN,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_LOGIN_REFUSED,
    CONF_REFRESH_TOKEN,
    CONF_SESSION_COOKIE,
    CONF_SESSION_EXPIRES_AT,
    DOMAIN,
    OPT_MCP_TOKEN_DIGEST,
    OPT_RECEIPT_INTERVAL,
)
from custom_components.coop_dk.coop_client import (
    DEFAULT_URL,
    TemporaryFailure,
    finish_email_login,
)
from custom_components.coop_dk.coop_client.email_login import LOGIN_PAGE_ORIGIN

pytest_plugins = ["coop_fixtures"]

INSTALLATION_ID = "TestInstallation0000001"
EMAIL = "test.person@example.invalid"
EMAIL_LOGIN_KEYS = {CONF_ID_TOKEN, CONF_SESSION_COOKIE, CONF_SESSION_EXPIRES_AT}
# The flow's own maker of the login's session, before any fixture replaces it.
FLOW_LOGIN_SESSION = config_flow._attempt_session


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


# Loggers of the test rig, not of Home Assistant or the integration: the fake Coop's access log
# records the test's own visit to the login link, and the test harness logs its mock storage.
_RIG_LOGGERS = ("aiohttp.access", "pytest_homeassistant_custom_component")


def home_assistant_log(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith(_RIG_LOGGERS)
    )


async def start(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email"
    return dict(result)


async def type_email(hass: HomeAssistant, flow_id: str, typed: str = EMAIL) -> dict[str, Any]:
    return dict(
        await hass.config_entries.flow.async_configure(flow_id, {CONF_EMAIL_OR_PHONE: typed})
    )


def falls_back(result: dict[str, Any]) -> None:
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login"
    assert result["errors"] == {"base": "email_login_unavailable"}


async def start_paste_back(hass: HomeAssistant) -> dict[str, Any]:
    """The paste-back login, as the email login's fallback. With the fake's one-step login
    (`login_pages` off) the authorize request answers with the code at once, which the email
    login does not expect: it stops at its first request."""
    result = await type_email(hass, (await start(hass))["flow_id"])
    falls_back(result)
    return result


async def owner_approves(http: aiohttp.ClientSession, mitid_link: str) -> str:
    """The owner's browser after MitID: the deep-link confirmation page's address."""
    async with http.get(mitid_link, allow_redirects=False) as response:
        assert response.status == 302
        return response.headers["Location"]


async def start_email_login(
    hass: HomeAssistant, fake: FakeCoop, typed: str = EMAIL
) -> dict[str, Any]:
    fake.login_pages = True
    result = await type_email(hass, (await start(hass))["flow_id"], typed)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email_login"
    assert not result["errors"]
    return result


async def final_address(http: aiohttp.ClientSession, link: str) -> str:
    """Where the fake's login sends the browser at the end: the address the owner pastes."""
    async with http.get(link, allow_redirects=False) as response:
        location = response.headers["Location"]
    assert location.startswith("https://mobile-app/auth-redirect?")
    return location


async def paste(hass: HomeAssistant, flow_id: str, address: str) -> dict[str, Any]:
    return dict(await hass.config_entries.flow.async_configure(flow_id, {"address": address}))


async def test_the_whole_setup_with_one_list(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    result = await start_paste_back(hass)
    link = result["description_placeholders"]["link"]

    # The browser stopped at the MitID hand-off: the flow answers with the next address.
    next_page = "https://idp.coopdk.lobyco.net/login/continue?step=2"
    hand_off = "https://app.coop.dk/mitid-authentication?url=" + quote(next_page, safe="")
    result = await paste(hass, result["flow_id"], hand_off)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login_next"
    assert result["description_placeholders"]["link"] == next_page
    assert not result["errors"]

    address = await final_address(ha_http, link)
    fake.requests.clear()
    result = await paste(hass, result["flow_id"], address)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Coop"
    data = result["data"]
    assert "config_url" not in data
    assert data[CONF_LIST_ID] == 1001
    assert len(data[CONF_INSTALLATION_ID]) == 22
    assert data[CONF_ACCESS_TOKEN].startswith("fake-at-")
    assert data[CONF_REFRESH_TOKEN].startswith("fake-rt-")
    assert isinstance(data[CONF_EXPIRES_AT], float)
    assert result["result"].options == {}
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED
    code = parse_qs(urlsplit(address).query)["code"][0]
    logged = home_assistant_log(caplog)
    for secret in (link, hand_off, next_page, address, code, *data.values()):
        if isinstance(secret, str) and len(secret) > 12:
            assert secret not in logged
    # The code exchange and the lists; loading the entry sends nothing more.
    assert [(r.method, r.path) for r in fake.requests] == [
        ("POST", "/oauth2/token"),
        ("GET", LIST_PATH),
        # The new entry loads, and reads the list once for the to-do entity and the last
        # receipt once for its sensor.
        ("GET", "/appconfig/v1/AppConfiguration"),
        ("GET", f"{LIST_PATH}/1001/items"),
        ("GET", f"{RECEIPT_PATH}/list"),
        ("GET", f"{RECEIPT_PATH}/rcpt-0002"),
    ]


def test_the_configuration_address_is_the_coop_app_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.undo()  # the fixtures point it at the fake Coop
    assert DEFAULT_URL == "https://api.coopdk.lobyco.net/appconfig/v1/AppConfiguration"
    assert const.CONFIG_URL == DEFAULT_URL


async def test_the_first_form_asks_for_the_email_or_phone_only(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    result = await start(hass)
    assert result["data_schema"] is not None
    (key,) = result["data_schema"].schema
    assert str(key) == CONF_EMAIL_OR_PHONE
    assert key.default is probatio.UNDEFINED
    assert not result["errors"]
    # Reading the configuration is the only request; the login starts when the email is sent.
    assert [(r.method, r.path) for r in fake.requests] == [
        ("GET", "/appconfig/v1/AppConfiguration")
    ]
    assert login_sessions == []


def test_the_login_pages_are_coop_s(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # the fixtures point it at the fake Coop
    assert const.LOGIN_PAGE_ORIGIN == LOGIN_PAGE_ORIGIN == "https://idp.coopdk.lobyco.net"


async def test_the_login_s_own_session_adds_no_header_and_keeps_its_own_cookies(
    hass: HomeAssistant,
) -> None:
    first = config_flow._attempt_session()
    second = config_flow._attempt_session()
    try:
        assert dict(first.headers) == {}
        assert isinstance(first.cookie_jar, aiohttp.CookieJar)
        assert first.cookie_jar is not second.cookie_jar
        assert first.connector is not second.connector
    finally:
        await first.close()
        await second.close()


async def test_the_login_s_own_session_trusts_what_home_assistant_s_sessions_trust(
    hass: HomeAssistant,
) -> None:
    session = config_flow._attempt_session()
    connector = session.connector
    assert isinstance(connector, aiohttp.TCPConnector)
    # aiohttp keeps the context it was given as it is; it has no public reader for it.
    assert connector._ssl is ssl_util.get_default_context()
    assert session.connector_owner
    await session.close()
    assert connector.closed


async def test_an_unreachable_configuration_offers_a_retry(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake_base: str,
    config_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(const, "CONFIG_URL", f"{fake_base}/nothing-here")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}
    assert result["data_schema"] is not None
    assert list(result["data_schema"].schema) == []

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}

    monkeypatch.setattr(const, "CONFIG_URL", config_url)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email"
    assert not result["errors"]


async def test_a_bad_address_is_a_form_error_and_sends_nothing(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    result = await start_paste_back(hass)
    state = parse_qs(urlsplit(result["description_placeholders"]["link"]).query)["state"][0]
    fake.requests.clear()
    result = await paste(hass, result["flow_id"], "https://example.invalid/somewhere?code=x")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login"
    assert result["errors"] == {"address": "bad_address"}
    # Well formed, but longer than any address of the login.
    too_long = "https://mobile-app/auth-redirect?" + urlencode(
        {"code": "made-up-code", "state": state, "pad": "x" * 9000}
    )
    result = await paste(hass, result["flow_id"], too_long)
    assert result["errors"] == {"address": "bad_address"}
    assert fake.requests == []


async def test_an_earlier_login_s_address_has_its_own_error_and_logs_only_the_reason(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.coop_dk")
    result = await start_paste_back(hass)
    link = result["description_placeholders"]["link"]
    fake.requests.clear()
    earlier = "https://mobile-app/auth-redirect?" + urlencode(
        {"code": "made-up-code", "state": "EarlierState"}
    )
    result = await paste(hass, result["flow_id"], earlier)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login"
    assert result["errors"] == {"address": "earlier_login"}
    # The same login goes on: its link is unchanged, and nothing was sent.
    assert result["description_placeholders"]["link"] == link
    assert fake.requests == []
    log = home_assistant_log(caplog)
    assert "the address is from an earlier login" in log
    assert "made-up-code" not in log
    assert "EarlierState" not in log


async def test_a_refused_code_starts_a_new_login(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    result = await start_paste_back(hass)
    link = result["description_placeholders"]["link"]
    state = parse_qs(urlsplit(link).query)["state"][0]
    made_up = "https://mobile-app/auth-redirect?" + urlencode(
        {"code": "made-up-code", "state": state}
    )
    result = await paste(hass, result["flow_id"], made_up)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login"
    assert result["errors"] == {"base": "code_refused"}
    new_link = result["description_placeholders"]["link"]
    assert new_link != link
    result = await paste(hass, result["flow_id"], await final_address(ha_http, new_link))
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_several_lists_the_owner_picks_one(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    fake.lists[1002] = FakeList(1002, "Opdigtet sommerhus")
    result = await start_paste_back(hass)
    link = result["description_placeholders"]["link"]
    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pick_list"
    result = dict(
        await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_LIST_ID: "1002"})
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_LIST_ID] == 1002


async def test_no_list_aborts(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    fake.lists.clear()
    result = await start_paste_back(hass)
    link = result["description_placeholders"]["link"]
    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_lists"


def entry_for(
    fake: FakeCoop, kept: dict[str, Any] | None = None, /, **options: str
) -> MockConfigEntry:
    tokens = logged_in(fake)
    return MockConfigEntry(
        domain=DOMAIN,
        title="Coop",
        data={
            CONF_INSTALLATION_ID: INSTALLATION_ID,
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_EXPIRES_AT: tokens.expires_at,
            CONF_LIST_ID: 1002,
            **(kept or {}),
        },
        options=options,
    )


def a_list_of_one_item(fake: FakeCoop) -> None:
    """The entries' list, 1002, at the fake, with one made-up item."""
    fake.lists[1002] = FakeList(1002, "Opdigtet sommerhus", {3001: FakeItem(3001, "Testost")})


async def reads_the_list_after_reloading(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The reload that follows a re-login sets the entry up with the new data, and reads the list."""
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    coordinator = entry.runtime_data.coordinator
    assert coordinator.last_update_success
    assert [i.id for i in coordinator.data] == [3001]


# What an earlier email login kept in the entry.
EARLIER_EMAIL = "earlier.person@example.invalid"
EARLIER_EMAIL_LOGIN: dict[str, Any] = {
    CONF_EMAIL_OR_PHONE: EARLIER_EMAIL,
    CONF_ID_TOKEN: "made-up-earlier-id-token",
    CONF_SESSION_COOKIE: "made-up-earlier-session",
    CONF_SESSION_EXPIRES_AT: 5000.0,
}


async def test_only_one_entry(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry_for(fake).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_reauth_changes_the_tokens_only(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry = entry_for(fake, **{OPT_MCP_TOKEN_DIGEST: "ab" * 32})
    entry.add_to_hass(hass)
    old = dict(entry.data)
    fake.requests.clear()

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert fake.requests == []

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "email"
    result = await type_email(hass, result["flow_id"])
    falls_back(result)
    assert result["description_placeholders"] is not None
    link = result["description_placeholders"]["link"]
    assert parse_qs(urlsplit(link).query)["app_installation_id"] == [INSTALLATION_ID]

    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_ACCESS_TOKEN] != old[CONF_ACCESS_TOKEN]
    assert entry.data[CONF_REFRESH_TOKEN] != old[CONF_REFRESH_TOKEN]
    assert {k: v for k, v in entry.data.items() if k in {CONF_LIST_ID, CONF_INSTALLATION_ID}} == {
        CONF_LIST_ID: 1002,
        CONF_INSTALLATION_ID: INSTALLATION_ID,
    }
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: "ab" * 32}
    # Logging in again lists nothing: the list stays the one chosen.
    assert fake.sent("GET", "/shopping-list") == []
    await hass.async_block_till_done()


# The email login.

WEB_VIEW_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; sdk_gphone64_arm64 Build/UE1A.230829.050; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/113.0.5672.136 Mobile Safari/537.36"
)
# Headers aiohttp adds itself, which the web view also sends in its own form.
TRANSPORT = {"Host", "Accept-Encoding", "Content-Length"}


async def test_the_whole_setup_by_email(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    fake_base: str,
    login_sessions: list[aiohttp.ClientSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    result = await start_email_login(hass, fake, f"  {EMAIL}\n")
    link = result["description_placeholders"]["link"]
    assert link.startswith(f"{fake_base}/api/web/v1/Session?")
    (session,) = login_sessions
    assert not session.closed
    (email_call,) = fake.sent("POST", "/api/web/v1/session/auth-redirect")
    assert email_call.body is not None
    assert email_call.body["emailOrPhone"] == EMAIL

    pasted = await owner_approves(ha_http, link)
    result = await paste(hass, result["flow_id"], pasted)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_EMAIL_OR_PHONE] == EMAIL
    assert data[CONF_ID_TOKEN] == "fake-id-token"
    assert data[CONF_SESSION_COOKIE] == fake.issued_session_cookie()
    assert data[CONF_SESSION_COOKIE]
    assert isinstance(data[CONF_SESSION_EXPIRES_AT], float)
    assert data[CONF_ACCESS_TOKEN].startswith("fake-at-")
    assert data[CONF_REFRESH_TOKEN].startswith("fake-rt-")
    assert data[CONF_LIST_ID] == 1001
    assert len(data[CONF_INSTALLATION_ID]) == 22
    assert session.closed
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED

    (exchange,) = fake.sent("POST", "/oauth2/token")
    assert exchange.form is not None
    logged = home_assistant_log(caplog)
    for secret in (
        EMAIL,
        link,
        pasted,
        exchange.form["code"],
        data[CONF_SESSION_COOKIE],
        data[CONF_ID_TOKEN],
        data[CONF_ACCESS_TOKEN],
        data[CONF_REFRESH_TOKEN],
    ):
        assert secret not in logged


async def test_the_login_s_session_is_closed_before_the_list_is_chosen(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    fake.lists[1002] = FakeList(1002, "Opdigtet sommerhus")
    result = await start_email_login(hass, fake)
    pasted = await owner_approves(ha_http, result["description_placeholders"]["link"])
    result = await paste(hass, result["flow_id"], pasted)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pick_list"
    assert login_sessions[0].closed
    result = dict(
        await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_LIST_ID: "1002"})
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_SESSION_COOKIE] == fake.issued_session_cookie()
    await hass.async_block_till_done()


async def test_the_email_call_carries_the_web_view_s_headers_and_no_home_assistant_one(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    fake_base: str,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    def flow_s_own() -> aiohttp.ClientSession:
        # The session exactly as the flow makes it. The start sends no cookie the fake checks,
        # so the default jar, which keeps none for the fake's IP address, is enough here; every
        # address is the fake's.
        session = FLOW_LOGIN_SESSION()
        login_sessions.append(session)
        return session

    with patch("custom_components.coop_dk.config_flow._attempt_session", flow_s_own):
        await start_email_login(hass, fake)
    (email_call,) = fake.sent("POST", "/api/web/v1/session/auth-redirect")
    sent = {k: v for k, v in email_call.headers.items() if k not in TRANSPORT}
    expected = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "da-DK",
        "User-Agent": WEB_VIEW_USER_AGENT,
        "Content-Type": "application/json",
        "Origin": fake_base,
        "X-Requested-With": "dk.coop.coopplus",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
    }
    assert sent == expected
    assert list(sent) == list(expected)
    # Every request of the start, after reading the configuration, has the web view's User-Agent.
    started = fake.requests[1:]
    assert [r.path for r in started] == [
        "/oauth2/auth",
        "/api/web/v1/session",
        "/ui/login/coopdk-login",
        "/ui/config/config.json",
        "/api/web/v1/session/auth-redirect",
    ]
    for request in started:
        assert request.headers["User-Agent"] == WEB_VIEW_USER_AGENT, request.path


async def test_a_re_login_by_email_fills_in_the_kept_email(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    entry = entry_for(
        fake,
        {**EARLIER_EMAIL_LOGIN, CONF_LOGIN_REFUSED: True},
        **{OPT_MCP_TOKEN_DIGEST: "ab" * 32},
    )
    entry.add_to_hass(hass)
    a_list_of_one_item(fake)
    old = dict(entry.data)
    fake.login_pages = True

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "email"
    assert result["data_schema"] is not None
    (key,) = result["data_schema"].schema
    kept = EARLIER_EMAIL
    assert key.default() == kept

    result = await type_email(hass, result["flow_id"], kept)
    assert result["step_id"] == "email_login"
    (email_call,) = fake.sent("POST", "/api/web/v1/session/auth-redirect")
    assert email_call.body is not None
    assert email_call.body["emailOrPhone"] == kept
    link = result["description_placeholders"]["link"]
    assert fake.sent("GET", "/oauth2/auth")[0].query["app_installation_id"] == INSTALLATION_ID
    result = await paste(hass, result["flow_id"], await owner_approves(ha_http, link))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert login_sessions[0].closed

    assert entry.data[CONF_ACCESS_TOKEN] != old[CONF_ACCESS_TOKEN]
    assert entry.data[CONF_SESSION_COOKIE] == fake.issued_session_cookie()
    assert entry.data[CONF_ID_TOKEN] == "fake-id-token"
    assert entry.data[CONF_SESSION_EXPIRES_AT] != old[CONF_SESSION_EXPIRES_AT]
    assert entry.data[CONF_EMAIL_OR_PHONE] == kept
    assert entry.data[CONF_LIST_ID] == 1002
    assert entry.data[CONF_INSTALLATION_ID] == INSTALLATION_ID
    assert CONF_LOGIN_REFUSED not in entry.data
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: "ab" * 32}
    assert fake.sent("GET", "/shopping-list") == []
    await reads_the_list_after_reloading(hass, entry)


async def test_a_re_login_by_paste_back_drops_the_email_login_s_keys(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry = entry_for(
        fake,
        {**EARLIER_EMAIL_LOGIN, CONF_LOGIN_REFUSED: True},
        **{OPT_MCP_TOKEN_DIGEST: "ab" * 32},
    )
    entry.add_to_hass(hass)
    a_list_of_one_item(fake)
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await type_email(hass, result["flow_id"])
    falls_back(result)
    link = result["description_placeholders"]["link"]
    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["reason"] == "reauth_successful"
    assert EMAIL_LOGIN_KEYS.isdisjoint(entry.data)
    assert entry.data[CONF_EMAIL_OR_PHONE] == EMAIL
    assert entry.data[CONF_LIST_ID] == 1002
    assert entry.data[CONF_INSTALLATION_ID] == INSTALLATION_ID
    assert CONF_LOGIN_REFUSED not in entry.data
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: "ab" * 32}
    await reads_the_list_after_reloading(hass, entry)


@pytest.mark.parametrize(
    ("switch", "value"),
    [
        ("login_bot_check", True),
        ("login_email_status", 502),
        ("login_email_shape", {"next": "somewhere"}),
    ],
)
async def test_an_unavailable_email_login_falls_back_to_the_paste_back_login(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
    caplog: pytest.LogCaptureFixture,
    switch: str,
    value: object,
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.coop_dk")
    fake.login_pages = True
    setattr(fake, switch, value)
    result = await type_email(hass, (await start(hass))["flow_id"])
    falls_back(result)
    (session,) = login_sessions
    assert session.closed
    assert "the email login stopped" in home_assistant_log(caplog)
    assert EMAIL not in home_assistant_log(caplog)

    # The owner's browser gets past what stopped Home Assistant; the browser stand-in uses the
    # fake's one-step login.
    setattr(fake, switch, FakeCoop().__dict__[switch])
    fake.login_pages = False
    link = result["description_placeholders"]["link"]
    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_EMAIL_OR_PHONE] == EMAIL
    assert EMAIL_LOGIN_KEYS.isdisjoint(result["data"])
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    "typed", ["", "   ", "a" * 239 + "@example.invalid"], ids=["empty", "blank", "255"]
)
async def test_a_bad_email_is_a_form_error_and_sends_nothing(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
    typed: str,
) -> None:
    result = await start(hass)
    fake.requests.clear()
    result = await type_email(hass, result["flow_id"], typed)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email"
    assert result["errors"] == {CONF_EMAIL_OR_PHONE: "bad_email"}
    assert fake.requests == []
    assert login_sessions == []


async def test_an_email_of_254_characters_is_sent(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    longest = "a" * 238 + "@example.invalid"
    assert len(longest) == 254
    await start_email_login(hass, fake, f" {longest} ")
    (email_call,) = fake.sent("POST", "/api/web/v1/session/auth-redirect")
    assert email_call.body is not None
    assert email_call.body["emailOrPhone"] == longest


def other_login_s_app_link(fake_base: str) -> str:
    back = f"{fake_base}/oauth2/auth?" + urlencode(
        {
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "state": "EarlierState1",
            "login_verifier": "made-up-verifier",
        }
    )
    return "coop-member://callback/mitid-result?" + urlencode({"returnUrl": back})


async def test_a_wrong_paste_is_a_field_error_and_the_same_attempt_goes_on(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    fake_base: str,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    result = await start_email_login(hass, fake)
    link = result["description_placeholders"]["link"]
    pasted = await owner_approves(ha_http, link)
    fake.requests.clear()
    for wrong, error in [
        ("hello there", "bad_address"),
        (other_login_s_app_link(fake_base), "earlier_login"),
        (pasted + "&pad=" + "x" * 8192, "bad_address"),
    ]:
        result = await paste(hass, result["flow_id"], wrong)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "email_login"
        assert result["errors"] == {"address": error}
        assert result["description_placeholders"]["link"] == link
    assert fake.requests == []
    (session,) = login_sessions
    assert not session.closed

    result = await paste(hass, result["flow_id"], pasted)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert session.closed
    await hass.async_block_till_done()


async def test_an_unexpected_answer_while_finishing_falls_back(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    result = await start_email_login(hass, fake)
    pasted = await owner_approves(ha_http, result["description_placeholders"]["link"])
    fake.fail_with = 400
    result = await paste(hass, result["flow_id"], pasted)
    falls_back(result)
    assert login_sessions[0].closed


async def test_coop_unreachable_while_starting_asks_for_the_email_again(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unreachable(*args: Any, **kwargs: Any) -> None:
        raise TemporaryFailure("could not reach Coop's login (made up)")

    monkeypatch.setattr(config_flow, "start_email_login", unreachable)
    result = await type_email(hass, (await start(hass))["flow_id"])
    assert result["step_id"] == "email"
    assert result["errors"] == {"base": "cannot_connect"}
    (key,) = result["data_schema"].schema
    assert key.default() == EMAIL
    (session,) = login_sessions
    assert session.closed


async def test_coop_unreachable_while_finishing_spends_the_attempt(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unreachable(*args: Any, **kwargs: Any) -> None:
        raise TemporaryFailure("the code exchange answered 503")

    result = await start_email_login(hass, fake)
    pasted = await owner_approves(ha_http, result["description_placeholders"]["link"])
    monkeypatch.setattr(config_flow, "finish_email_login", unreachable)
    result = await paste(hass, result["flow_id"], pasted)
    assert result["step_id"] == "email"
    assert result["errors"] == {"base": "cannot_connect"}
    assert login_sessions[0].closed

    # A new attempt, with a session of its own.
    monkeypatch.setattr(config_flow, "finish_email_login", finish_email_login)
    result = await type_email(hass, result["flow_id"])
    assert result["step_id"] == "email_login"
    assert len(login_sessions) == 2
    assert not login_sessions[1].closed


async def test_an_unexpected_fault_while_finishing_ends_the_attempt(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    finishes: list[str] = []

    async def faulty(*args: Any, **kwargs: Any) -> None:
        finishes.append("called")
        raise RuntimeError("a fault that is not Coop's (made up)")

    result = await start_email_login(hass, fake)
    pasted = await owner_approves(ha_http, result["description_placeholders"]["link"])
    monkeypatch.setattr(config_flow, "finish_email_login", faulty)
    with pytest.raises(RuntimeError):
        await paste(hass, result["flow_id"], pasted)
    assert login_sessions[0].closed
    assert finishes == ["called"]

    # Home Assistant keeps the flow on its step; the spent attempt is not pasted into again.
    fake.requests.clear()
    with pytest.raises(AssertionError):
        await paste(hass, result["flow_id"], pasted)
    assert finishes == ["called"]
    assert fake.requests == []


async def test_an_abandoned_login_closes_its_session(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    login_sessions: list[aiohttp.ClientSession],
) -> None:
    result = await start_email_login(hass, fake)
    (session,) = login_sessions
    assert not session.closed
    hass.config_entries.flow.async_abort(result["flow_id"])
    await hass.async_block_till_done()
    assert session.closed


async def create_token(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "create_token"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"] is not None
    token = result["description_placeholders"]["token"]
    assert entry.options.get(OPT_MCP_TOKEN_DIGEST) != hashlib.sha256(token.encode()).hexdigest()
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return str(token)


async def test_the_options_keep_only_the_token_digest(
    hass: HomeAssistant,
    ha_http: aiohttp.ClientSession,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    entry = entry_for(fake)
    entry.add_to_hass(hass)

    first = await create_token(hass, entry)
    assert len(first) >= 43
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: hashlib.sha256(first.encode()).hexdigest()}
    assert first not in repr(entry.as_dict())

    second = await create_token(hass, entry)
    assert second != first
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: hashlib.sha256(second.encode()).hexdigest()}

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_token"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {}
    logged = home_assistant_log(caplog)
    assert first not in logged
    assert second not in logged


async def open_receipt_interval(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert "receipt_interval" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "receipt_interval"}
    )
    assert result["type"] is FlowResultType.FORM
    return dict(result)


async def test_the_receipt_interval_is_3_hours_by_default(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry = entry_for(fake)
    entry.add_to_hass(hass)
    result = await open_receipt_interval(hass, entry)
    (key,) = result["data_schema"].schema
    assert key == OPT_RECEIPT_INTERVAL
    assert key.default() == 3


async def test_the_receipt_interval_takes_1_hour_and_refuses_0(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry = entry_for(fake, **{OPT_MCP_TOKEN_DIGEST: "ab" * 32})
    entry.add_to_hass(hass)
    flow_id = (await open_receipt_interval(hass, entry))["flow_id"]
    for wrong in (0, 25):
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                flow_id, {OPT_RECEIPT_INTERVAL: wrong}
            )
    result = await hass.config_entries.options.async_configure(flow_id, {OPT_RECEIPT_INTERVAL: 1})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {OPT_MCP_TOKEN_DIGEST: "ab" * 32, OPT_RECEIPT_INTERVAL: 1}
    assert fake.requests == []


async def test_the_receipt_interval_form_shows_the_chosen_one(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    entry = entry_for(fake)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={OPT_RECEIPT_INTERVAL: 6})
    result = await open_receipt_interval(hass, entry)
    (key,) = result["data_schema"].schema
    assert key.default() == 6
