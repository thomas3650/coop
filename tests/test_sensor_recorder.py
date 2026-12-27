"""The Last receipt sensor's lines stay out of the recorder; the store, the total and the time are
kept. A module of its own: the recorder must start before Home Assistant does."""

from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import FakeCoop
from homeassistant.components.recorder.core import Recorder
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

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

SENSOR = "sensor.coop_last_receipt"


@pytest.fixture(autouse=True)
def _custom_integrations(recorder_mock: Recorder, enable_custom_integrations: None) -> None:
    """Start the recorder, then let Home Assistant load integrations from custom_components."""


async def test_the_lines_stay_out_of_the_recorder(
    recorder_mock: Recorder, hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    start = dt_util.utcnow()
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
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(SENSOR)
    assert state is not None
    assert "lines" in state.attributes

    await async_wait_recording_done(hass)
    history = await recorder_mock.async_add_executor_job(
        get_significant_states, hass, start, None, [SENSOR]
    )
    (recorded,) = history[SENSOR]
    assert isinstance(recorded, State)
    assert "lines" not in recorded.attributes
    assert recorded.attributes["store_name"] == "Opdigtet Butik"
    assert recorded.attributes["total_ore"] == 4000
    assert recorded.attributes["line_count"] == 2
    assert recorded.state == state.state
