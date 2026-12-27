"""The coordinator: one read at setup, then once per read interval; an MCP read feeds it with no
call of its own; a failed read waits for the next one; a refused refresh asks for a new login."""

from datetime import timedelta
from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, FakeCoop
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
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
    OPT_READ_INTERVAL,
)
from custom_components.coop_dk.coordinator import CoopRuntime

pytest_plugins = ["coop_fixtures"]

ITEMS = f"{LIST_PATH}/1001/items"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


def list_reads(fake: FakeCoop) -> int:
    return len(fake.sent("GET", ITEMS))


async def set_up(
    hass: HomeAssistant, fake: FakeCoop, *, expires_in: float = 3600, **options: Any
) -> MockConfigEntry:
    held = logged_in(fake, expires_in=expires_in)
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
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


def runtime(entry: MockConfigEntry) -> CoopRuntime:
    data = entry.runtime_data
    assert isinstance(data, CoopRuntime)
    return data


async def later(hass: HomeAssistant, minutes: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_reads_the_list_once(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> None:
    entry = await set_up(hass, fake)
    assert entry.state is ConfigEntryState.LOADED
    coordinator = runtime(entry).coordinator
    assert list_reads(fake) == 1
    assert {i.id for i in coordinator.data} == {2001, 2002}
    assert coordinator.update_interval == timedelta(minutes=60)


async def test_the_list_is_read_once_per_interval(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake, **{OPT_READ_INTERVAL: 30})
    await later(hass, 20)
    assert list_reads(fake) == 1
    await later(hass, 31)
    assert list_reads(fake) == 2


async def test_a_failed_read_waits_for_the_next_interval(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    entry = await set_up(hass, fake)
    assert entry.state is ConfigEntryState.LOADED
    coordinator = runtime(entry).coordinator
    assert not coordinator.last_update_success
    # The failure names which one it was, not only its kind.
    assert "TemporaryFailure: the remote configuration answered 503" in str(
        coordinator.last_exception
    )
    sent = len(fake.requests)
    await later(hass, 30)
    assert len(fake.requests) == sent
    fake.fail_with = None
    await later(hass, 61)
    assert coordinator.last_update_success
    assert {i.id for i in coordinator.data} == {2001, 2002}


async def test_an_mcp_read_feeds_the_coordinator(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = await set_up(hass, fake)
    data = runtime(entry)
    fake.lists[1001].items[2001].state = "Completed"
    await data.hub.get_list()
    assert list_reads(fake) == 2
    assert all(i.shopped for i in data.coordinator.data)


async def test_a_refused_refresh_asks_for_a_new_login(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    entry = await set_up(hass, fake, expires_in=-1)
    assert entry.state is ConfigEntryState.LOADED
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
    sent = len(fake.requests)
    await later(hass, 61)
    assert len(fake.requests) == sent


async def test_unloading_stops_the_reads(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> None:
    entry = await set_up(hass, fake)
    hub = runtime(entry).hub
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, 61)
    assert list_reads(fake) == 1
    await hub.get_list()  # an agent's call still in flight at unload; nobody listens
    assert list_reads(fake) == 2


async def test_the_read_interval_option(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> None:
    entry = await set_up(hass, fake)
    coordinator = runtime(entry).coordinator
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "read_interval"}
    )
    assert result["type"] is FlowResultType.FORM
    for wrong in (14, 1441):
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                result["flow_id"], {OPT_READ_INTERVAL: wrong}
            )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {OPT_READ_INTERVAL: 15}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options[OPT_READ_INTERVAL] == 15
    assert runtime(entry).coordinator is coordinator
    assert coordinator.update_interval == timedelta(minutes=15)
    assert list_reads(fake) == 1
