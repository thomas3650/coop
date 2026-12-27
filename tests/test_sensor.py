"""The Last receipt sensor: the newest receipt's purchase time, store, total and lines, read at setup
and then once per receipt interval."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from coop_helpers import logged_in
from fake_coop import RECEIPT_PATH, FakeCoop, FakeReceipt, FakeReceiptLine, build_receipt_page
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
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
    OPT_RECEIPT_INTERVAL,
)
from custom_components.coop_dk.coordinator import CoopRuntime

pytest_plugins = ["coop_fixtures"]

SENSOR = "sensor.coop_last_receipt"
RECEIPT_LIST = f"{RECEIPT_PATH}/list"
COPENHAGEN = ZoneInfo("Europe/Copenhagen")


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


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


def sensor(hass: HomeAssistant) -> Any:
    state = hass.states.get(SENSOR)
    assert state is not None
    return state


def receipt_reads(fake: FakeCoop) -> int:
    return len(fake.sent("GET", RECEIPT_LIST))


async def later(hass: HomeAssistant, hours: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=hours))
    await hass.async_block_till_done(wait_background_tasks=True)


def unparsed_first(fake: FakeCoop) -> None:
    page = build_receipt_page([FakeReceiptLine("TESTÆBLER", "12,50")], total="99,00", vat="2,50")
    fake.receipts.insert(
        0, FakeReceipt("rcpt-bad", "2026-01-16T10:00:00Z", "Testbutik", 99.0, page)
    )


async def test_the_state_is_the_purchase_time(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake)
    state = sensor(hass)
    assert dt_util.parse_datetime(state.state) == datetime(2026, 1, 15, 17, 30, tzinfo=COPENHAGEN)
    assert state.attributes["device_class"] == "timestamp"


async def test_the_attributes_are_the_parsed_receipt(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake)
    attributes = dict(sensor(hass).attributes)
    assert attributes.pop("friendly_name") == "Coop Last receipt"
    assert attributes.pop("device_class") == "timestamp"
    assert attributes == {
        "store_name": "Opdigtet Butik",
        "total_ore": 4000,
        "total_kroner": "40.00",
        "parsed": True,
        "line_count": 2,
        "lines": [
            {
                "text": "TESTMÆLK",
                "quantity": 2,
                "line_total_ore": 2590,
                "line_total_kroner": "25.90",
                "discounts": [
                    {"label": "Rabat 2 stk", "amount_ore": -590, "amount_kroner": "-5.90"}
                ],
            },
            {
                "text": "OPDIGTET RUGBRØD",
                "quantity": 1,
                "line_total_ore": 2000,
                "line_total_kroner": "20.00",
                "discounts": [],
            },
        ],
    }


async def test_an_unparsed_receipt_has_no_lines(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    unparsed_first(fake)
    await set_up(hass, fake)
    state = sensor(hass)
    assert dt_util.parse_datetime(state.state) == datetime(2026, 1, 16, 10, 0, tzinfo=COPENHAGEN)
    attributes = dict(state.attributes)
    del attributes["friendly_name"], attributes["device_class"]
    assert attributes == {
        "store_name": "Testbutik",
        "total_ore": 9900,
        "total_kroner": "99.00",
        "parsed": False,
    }


async def test_a_small_mismatch_receipt_has_lines_and_warning(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    from dataclasses import replace

    from fake_coop import FakeReceiptLine, build_receipt_page

    page = build_receipt_page(
        lines=[
            FakeReceiptLine(
                "2 x TESTØL", "29,90", "14,95", [("Rabat", "-4,90"), ("Rabat", "-0,02")]
            ),
            FakeReceiptLine("2 x PANT", "2,00", "1,00"),
        ],
        total="27,00",
        vat="5,40",
    )
    fake.receipts[0] = replace(fake.receipts[0], total_value=27.0, page=page)
    await set_up(hass, fake)
    attributes = dict(sensor(hass).attributes)
    assert attributes["parsed"] is True
    assert attributes["warning"] == "the lines do not add up to the total (off by -0.02 kr)"
    assert attributes["line_count"] == 2


async def test_no_receipt_is_unknown(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> None:
    fake.receipts = []
    await set_up(hass, fake)
    state = sensor(hass)
    assert state.state == STATE_UNKNOWN
    assert "lines" not in state.attributes


async def test_setup_reads_the_list_page_and_the_receipt_once(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake)
    assert receipt_reads(fake) == 1
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0002")) == 1


async def test_the_sensor_is_on_the_coop_device(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake)
    registry = er.async_get(hass)
    last = registry.async_get(SENSOR)
    shared_list = registry.async_get("todo.coop_shared_list")
    assert last is not None and shared_list is not None
    assert last.device_id == shared_list.device_id is not None


async def test_the_receipt_is_read_every_3_hours_by_default(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = await set_up(hass, fake)
    assert runtime(entry).receipt_coordinator.update_interval == timedelta(hours=3)
    await later(hass, 2)
    assert receipt_reads(fake) == 1
    await later(hass, 3.1)
    assert receipt_reads(fake) == 2
    # The receipt was parsed at setup: its page is not read again.
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0002")) == 1


async def test_the_interval_follows_the_option(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = await set_up(hass, fake, **{OPT_RECEIPT_INTERVAL: 1})
    coordinator = runtime(entry).receipt_coordinator
    assert coordinator.update_interval == timedelta(hours=1)
    hass.config_entries.async_update_entry(entry, options={OPT_RECEIPT_INTERVAL: 5})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert runtime(entry).receipt_coordinator is coordinator
    assert coordinator.update_interval == timedelta(hours=5)
    assert receipt_reads(fake) == 1


async def test_a_new_receipt_is_read_at_the_next_interval(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    await set_up(hass, fake)
    unparsed_first(fake)
    await later(hass, 3.1)
    assert sensor(hass).attributes["store_name"] == "Testbutik"
    await later(hass, 6.2)
    # An unparsed last receipt is not fetched again on the next read.
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-bad")) == 1


async def test_a_failed_read_leaves_the_sensor_unavailable_until_the_next(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    await set_up(hass, fake)
    assert sensor(hass).state == STATE_UNAVAILABLE
    sent = receipt_reads(fake)
    await later(hass, 2)
    assert receipt_reads(fake) == sent
    fake.fail_with = None
    await later(hass, 3.1)
    assert sensor(hass).state != STATE_UNAVAILABLE


async def test_a_refused_login_starts_one_reauthentication(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    entry = await set_up(hass, fake, expires_in=-1)
    assert sensor(hass).state == STATE_UNAVAILABLE
    assert isinstance(runtime(entry).receipt_coordinator.last_exception, ConfigEntryAuthFailed)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
    sent = len(fake.requests)
    await later(hass, 3.1)
    assert len(fake.requests) == sent


async def test_unloading_stops_the_receipt_reads(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    entry = await set_up(hass, fake)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, 3.1)
    assert receipt_reads(fake) == 1
