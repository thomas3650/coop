"""The integration loads in Home Assistant."""

from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, RECEIPT_PATH, FakeCoop
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

# Imported before Home Assistant puts its test config directory, which has a
# `custom_components` package of its own, on the path.
from custom_components import coop_dk
from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_LOGIN_REFUSED,
    CONF_REFRESH_AT,
    CONF_REFRESH_REFUSED,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    OPT_MCP_TOKEN_DIGEST,
)
from custom_components.coop_dk.hub import Hub

pytest_plugins = ["coop_fixtures"]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


async def test_setup(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    assert DOMAIN in hass.config.components


def test_has_a_config_schema() -> None:
    """hassfest rejects an integration with async_setup and no CONFIG_SCHEMA."""
    assert coop_dk.CONFIG_SCHEMA({}) == {}


def state_of(entry: MockConfigEntry) -> ConfigEntryState:
    state: ConfigEntryState = entry.state
    return state


async def test_loading_an_entry_reads_the_list_and_the_last_receipt_once(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    held = logged_in(fake)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_INSTALLATION_ID: "TestInstallation0000001",
            CONF_ACCESS_TOKEN: held.access_token,
            CONF_REFRESH_TOKEN: held.refresh_token,
            CONF_EXPIRES_AT: held.expires_at,
            CONF_REFRESH_AT: held.refresh_at,
            CONF_LIST_ID: 1001,
        },
        options={OPT_MCP_TOKEN_DIGEST: "ab" * 32},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state_of(entry) is ConfigEntryState.LOADED
    assert isinstance(entry.runtime_data.hub, Hub)
    assert [(r.method, r.path) for r in fake.requests] == [
        ("GET", "/appconfig/v1/AppConfiguration"),
        ("GET", f"{LIST_PATH}/1001/items"),
        ("GET", f"{RECEIPT_PATH}/list"),
        ("GET", f"{RECEIPT_PATH}/rcpt-0002"),
    ]
    fake.requests.clear()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state_of(entry) is ConfigEntryState.NOT_LOADED
    assert fake.requests == []


# The entities a loaded entry has.
ENTITIES = ("todo.coop_shared_list", "sensor.coop_last_receipt")


def entry_for(fake: FakeCoop, *, expires_in: float = 3600, **extra: Any) -> MockConfigEntry:
    held = logged_in(fake, expires_in=expires_in)
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_INSTALLATION_ID: "TestInstallation0000001",
            CONF_ACCESS_TOKEN: held.access_token,
            CONF_REFRESH_TOKEN: held.refresh_token,
            CONF_EXPIRES_AT: held.expires_at,
            CONF_REFRESH_AT: held.refresh_at,
            CONF_LIST_ID: 1001,
            **extra,
        },
    )


def re_login_flows(hass: HomeAssistant) -> list[str]:
    return [
        f["context"]["source"] for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    ]


async def test_a_refused_refresh_is_kept_in_the_entry(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    entry = entry_for(fake, expires_in=-1)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data[CONF_LOGIN_REFUSED] is True
    assert re_login_flows(hass) == [SOURCE_REAUTH]


async def test_an_entry_kept_refused_sends_nothing_across_setup_and_reload(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = entry_for(fake, **{CONF_LOGIN_REFUSED: True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state_of(entry) is ConfigEntryState.LOADED
    assert fake.requests == []
    assert entry.runtime_data.hub.login_needed
    for entity_id in ENTITIES:
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
    assert re_login_flows(hass) == [SOURCE_REAUTH]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state_of(entry) is ConfigEntryState.LOADED
    assert fake.requests == []
    for entity_id in ENTITIES:
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
    assert re_login_flows(hass) == [SOURCE_REAUTH]
    assert entry.data[CONF_LOGIN_REFUSED] is True


DAY = 24 * 3600


async def load(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_an_entry_without_a_refresh_time_refreshes_a_day_after_its_login(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = entry_for(fake, expires_in=6 * DAY - 60)
    data = {k: v for k, v in entry.data.items() if k != CONF_REFRESH_AT}
    entry = MockConfigEntry(domain=DOMAIN, data=data)
    await load(hass, entry)
    assert len(fake.sent("POST", "/oauth2/token")) == 1
    assert entry.data[CONF_REFRESH_TOKEN] != data[CONF_REFRESH_TOKEN]
    assert entry.data[CONF_REFRESH_AT] < entry.data[CONF_EXPIRES_AT] - 5 * DAY


async def test_an_entry_without_a_refresh_time_does_not_refresh_on_its_first_day(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = entry_for(fake, expires_in=6 * DAY + 3600)
    data = {k: v for k, v in entry.data.items() if k != CONF_REFRESH_AT}
    await load(hass, MockConfigEntry(domain=DOMAIN, data=data))
    assert fake.sent("POST", "/oauth2/token") == []


async def test_a_refused_early_refresh_keeps_the_entities_and_asks_for_no_login(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    entry = entry_for(fake, expires_in=5 * DAY, **{CONF_REFRESH_AT: 0.0})
    await load(hass, entry)
    for _ in range(2):
        for entity_id in ENTITIES:
            state = hass.states.get(entity_id)
            assert state is not None
            assert state.state != STATE_UNAVAILABLE
        assert re_login_flows(hass) == []
        assert CONF_LOGIN_REFUSED not in entry.data
        assert entry.data[CONF_REFRESH_REFUSED] is True
        # Kept in the entry: a reload does not send the refused refresh token again.
        assert len(fake.sent("POST", "/oauth2/token")) == 1
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_passing_401_with_a_refused_refresh_asks_for_no_login(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    fake.reject_bearer = True
    entry = entry_for(fake)
    await load(hass, entry)
    assert not entry.runtime_data.coordinator.last_update_success
    assert re_login_flows(hass) == []
    fake.reject_bearer = False
    await entry.runtime_data.coordinator.async_refresh()
    assert entry.runtime_data.coordinator.last_update_success
    assert len(fake.sent("POST", "/oauth2/token")) == 1
