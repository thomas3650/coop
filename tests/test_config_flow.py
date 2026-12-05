"""Setup: the paste-back login against the fake Coop, the list choice, re-authentication, and
the MCP token in the options."""

import hashlib
import logging
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import aiohttp
import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, FakeCoop, FakeList
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_CONFIG_URL,
    CONF_EXPIRES_AT,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    OPT_MCP_TOKEN_DIGEST,
)

pytest_plugins = ["coop_fixtures"]

INSTALLATION_ID = "TestInstallation0000001"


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


async def start(hass: HomeAssistant, config_url: str) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIG_URL: config_url}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "login"
    return dict(result)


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
    config_url: str,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    result = await start(hass, config_url)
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
    assert data[CONF_CONFIG_URL] == config_url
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
    ]


async def test_the_default_address_is_the_coop_app_configuration(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["data_schema"] is not None
    schema = result["data_schema"].schema
    key = next(k for k in schema if str(k) == CONF_CONFIG_URL)
    assert key.default() == "https://api.coopdk.lobyco.net/appconfig/v1/AppConfiguration"


async def test_an_address_that_is_not_https_is_refused_unsent(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake: FakeCoop
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIG_URL: "http://coop.example/appconfig"}
    )
    assert result["errors"] == {CONF_CONFIG_URL: "invalid_url"}
    assert fake.requests == []


async def test_an_unreachable_configuration_is_a_form_error(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, fake_base: str
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIG_URL: f"{fake_base}/nothing-here"}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_a_bad_address_is_a_form_error_and_sends_nothing(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    result = await start(hass, config_url)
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


async def test_a_refused_code_starts_a_new_login(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    result = await start(hass, config_url)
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
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    fake.lists[1002] = FakeList(1002, "Opdigtet sommerhus")
    result = await start(hass, config_url)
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
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    fake.lists.clear()
    result = await start(hass, config_url)
    link = result["description_placeholders"]["link"]
    result = await paste(hass, result["flow_id"], await final_address(ha_http, link))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_lists"


def entry_for(fake: FakeCoop, config_url: str, **options: str) -> MockConfigEntry:
    tokens = logged_in(fake)
    return MockConfigEntry(
        domain=DOMAIN,
        title="Coop",
        data={
            CONF_CONFIG_URL: config_url,
            CONF_INSTALLATION_ID: INSTALLATION_ID,
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_EXPIRES_AT: tokens.expires_at,
            CONF_LIST_ID: 1002,
        },
        options=options,
    )


async def test_only_one_entry(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    entry_for(fake, config_url).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_reauth_changes_the_tokens_only(
    hass: HomeAssistant, ha_http: aiohttp.ClientSession, config_url: str, fake: FakeCoop
) -> None:
    entry = entry_for(fake, config_url, **{OPT_MCP_TOKEN_DIGEST: "ab" * 32})
    entry.add_to_hass(hass)
    old = dict(entry.data)
    fake.requests.clear()

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert fake.requests == []

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "login"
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
    config_url: str,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    entry = entry_for(fake, config_url)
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
