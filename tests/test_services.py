"""The `coop_dk.get_receipts` action: the latest 25, every receipt since a date, or one receipt with
its lines; with the same answers as the MCP tools, and every input checked before a call to Coop."""

import json
from datetime import date
from typing import Any

import pytest
from coop_helpers import PageClock, daily_receipts, logged_in, no_page_pause
from fake_coop import RECEIPT_PATH, FakeCoop
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
from probatio import MultipleInvalid
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_REFRESH_AT,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.coop_dk.coop_client.receipts import PAGE_PAUSE

pytest_plugins = ["coop_fixtures"]

RECEIPT_LIST = f"{RECEIPT_PATH}/list"
PRIVATE = ("9999000011", "5550001", "777123", "Testvej", "12345678", "XXXX")


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


@pytest.fixture
def no_pause(monkeypatch: pytest.MonkeyPatch) -> PageClock:
    return no_page_pause(monkeypatch)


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


async def get_receipts(hass: HomeAssistant, **data: Any) -> dict[str, Any]:
    response = await hass.services.async_call(
        DOMAIN, "get_receipts", data, blocking=True, return_response=True
    )
    assert response is not None
    return dict(response)


def paths(fake: FakeCoop) -> list[str]:
    return [r.path for r in fake.requests]


async def test_nothing_gives_the_latest_receipts(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    answer = await get_receipts(hass)
    assert answer == {
        "receipts": [
            {
                "receipt_id": "rcpt-0002",
                "purchased_at": "2026-01-15T17:30:00+01:00",
                "store_name": "Opdigtet Butik",
                "total_ore": 4000,
                "total_kroner": "40.00",
                "currency": "DKK",
            },
            {
                "receipt_id": "rcpt-0001",
                "purchased_at": "2026-01-14T09:05:00+01:00",
                "store_name": "Testbyens Marked",
                "total_ore": 1250,
                "total_kroner": "12.50",
                "currency": "DKK",
            },
        ]
    }
    assert paths(fake) == [RECEIPT_LIST]


async def test_since_gives_the_walk_and_whether_it_is_complete(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, no_pause: None
) -> None:
    daily_receipts(fake, 60)
    answer = await get_receipts(hass, since="2026-11-01")
    assert answer["complete"] is True
    assert len(answer["receipts"]) == 31
    assert answer["receipts"][-1]["purchased_at"] == "2026-11-01T12:00:00+01:00"
    assert paths(fake) == [RECEIPT_LIST] * 2


async def test_actions_in_a_row_keep_the_pause_between_walks(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, no_pause: PageClock
) -> None:
    daily_receipts(fake, 60)
    for _ in range(3):
        await get_receipts(hass, since="2026-11-01")
    # Two pages a walk, one pause inside each walk and one before each walk after the first.
    assert paths(fake) == [RECEIPT_LIST] * 6
    assert no_pause.pauses == [PAGE_PAUSE] * 5


async def test_since_as_a_yaml_date(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, no_pause: None
) -> None:
    """A script's `since: 2026-11-01` reaches the action as a date."""
    daily_receipts(fake, 60)
    answer = await get_receipts(hass, since=date(2026, 11, 1))
    assert len(answer["receipts"]) == 31


async def test_a_walk_at_its_cap_says_so(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, no_pause: None
) -> None:
    daily_receipts(fake, 300)
    answer = await get_receipts(hass, since="2020-01-01")
    assert answer["complete"] is False
    assert len(answer["receipts"]) == 250
    assert set(paths(fake)) == {RECEIPT_LIST}


async def test_a_receipt_id_gives_the_receipt_with_its_lines(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    answer = await get_receipts(hass, receipt_id="rcpt-0001")
    assert answer["parsed"] is True
    assert answer["store_name"] == "Testbyens Marked"
    assert [line["text"] for line in answer["lines"]] == ["TESTÆBLER"]
    # The newest receipt was read at setup for the sensor; this one needs only its page.
    assert paths(fake) == [f"{RECEIPT_PATH}/rcpt-0001"]


async def test_a_small_mismatch_receipt_gives_lines_and_warning(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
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
    fake.receipts[1] = replace(fake.receipts[1], total_value=27.0, page=page)
    answer = await get_receipts(hass, receipt_id="rcpt-0001")
    assert answer["parsed"] is True
    assert answer["warning"] == "the lines do not add up to the total (off by -0.02 kr)"
    assert [line["text"] for line in answer["lines"]] == ["TESTØL", "PANT"]


async def test_a_parsed_receipt_is_answered_from_the_cache(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    answer = await get_receipts(hass, receipt_id="rcpt-0002")
    assert answer["lines"][0]["discounts"] == [
        {"label": "Rabat 2 stk", "amount_ore": -590, "amount_kroner": "-5.90"}
    ]
    assert fake.requests == []


async def test_the_answer_has_no_private_field(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    text = json.dumps(await get_receipts(hass, receipt_id="rcpt-0002"), ensure_ascii=False)
    text += json.dumps(await get_receipts(hass), ensure_ascii=False)
    for private in PRIVATE:
        assert private not in text


async def test_since_with_a_receipt_id_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    with pytest.raises(MultipleInvalid):
        await get_receipts(hass, since="2026-11-01", receipt_id="rcpt-0001")
    assert fake.requests == []


@pytest.mark.parametrize(
    "data",
    [
        {"receipt_id": "../list"},
        {"receipt_id": "a" * 65},
        {"receipt_id": ""},
        {"since": "2026-1-1"},
        {"since": "20260101"},
        {"since": "2026-02-30"},
        {"since": "2999-01-01"},
        {"since": date(2999, 1, 1)},
    ],
)
async def test_a_bad_input_is_refused_before_any_call(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, data: dict[str, Any]
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await get_receipts(hass, **data)
    assert raised.value.translation_key == "invalid_input"
    assert fake.requests == []


@pytest.mark.parametrize(
    "data",
    [
        {"since": 20260101},
        {"since": ["2026-11-01"]},
        {"receipt_id": 7},
        {"receipt_id": ["rcpt-0001"]},
        {"receipt_id": {"id": "rcpt-0001"}},
        {"limit": 5},
    ],
)
async def test_a_wrong_type_or_field_is_refused_by_the_schema(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop, data: dict[str, Any]
) -> None:
    with pytest.raises(MultipleInvalid):
        await get_receipts(hass, **data)
    assert fake.requests == []


async def test_an_unknown_receipt_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await get_receipts(hass, receipt_id="rcpt-9999")
    assert raised.value.translation_key == "receipt_not_found"
    assert paths(fake) == [RECEIPT_LIST]


async def test_a_coop_failure_is_an_error(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    with pytest.raises(HomeAssistantError) as raised:
        await get_receipts(hass)
    assert raised.value.translation_key == "coop_failed"


async def test_without_a_loaded_entry_it_is_refused(hass: HomeAssistant, fake: FakeCoop) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError) as raised:
        await get_receipts(hass)
    assert raised.value.translation_key == "not_loaded"
    assert fake.requests == []
