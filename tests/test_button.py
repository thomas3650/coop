"""The refresh button: a press reads the list and the last receipt at once; presses close together
share one read of each."""

from datetime import timedelta
from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, RECEIPT_PATH, FakeCoop
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_REFRESH_AT,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

pytest_plugins = ["coop_fixtures"]

BUTTON = "button.coop_refresh_list"
ITEMS = f"{LIST_PATH}/1001/items"
RECEIPT_LIST = f"{RECEIPT_PATH}/list"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


@pytest.fixture
async def entry(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> MockConfigEntry:
    held = logged_in(fake)
    loaded = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_INSTALLATION_ID: "TestInstallation0000001",
            CONF_ACCESS_TOKEN: held.access_token,
            CONF_REFRESH_TOKEN: held.refresh_token,
            CONF_EXPIRES_AT: held.expires_at,
            CONF_REFRESH_AT: held.refresh_at,
            CONF_LIST_ID: 1001,
        },
    )
    loaded.add_to_hass(hass)
    assert await hass.config_entries.async_setup(loaded.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    fake.requests.clear()
    return loaded


async def press(hass: HomeAssistant) -> None:
    await hass.services.async_call("button", "press", target={"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_the_button_is_on_the_coop_device(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    button = registry.async_get(BUTTON)
    shared_list = registry.async_get("todo.coop_shared_list")
    assert button is not None and shared_list is not None
    assert button.device_id == shared_list.device_id is not None


async def test_a_press_reads_the_list(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    fake.lists[1001].items[2001].state = "Completed"
    # Past the cool-down after the setup's read.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await press(hass)
    assert len(fake.sent("GET", ITEMS)) == 1
    state = hass.states.get("todo.coop_shared_list")
    assert state is not None
    assert state.state == "0"


async def test_presses_close_together_share_one_read(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    for _ in range(3):
        await press(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done(wait_background_tasks=True)
    # The first press reads at once; the other two share one read at the end of the cool-down.
    assert len(fake.sent("GET", ITEMS)) == 2


async def test_a_press_reads_the_last_receipt_too(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await press(hass)
    assert len(fake.sent("GET", ITEMS)) == 1
    assert len(fake.sent("GET", RECEIPT_LIST)) == 1


async def test_presses_close_together_share_one_receipt_read(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    for _ in range(3):
        await press(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(fake.sent("GET", RECEIPT_LIST)) == 2
