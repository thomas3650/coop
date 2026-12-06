"""The integration loads in Home Assistant."""

from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, RECEIPT_PATH, FakeCoop
from homeassistant.config_entries import ConfigEntryState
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
