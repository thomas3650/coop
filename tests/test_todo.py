"""The to-do entity: open items and Indkøbte varer; add, tick and untick through Home Assistant's
own services; rename, description changes and delete refused with nothing sent."""

from typing import Any

import pytest
from coop_helpers import logged_in
from fake_coop import LIST_PATH, FakeCoop, FakeItem
from homeassistant.components.todo.const import DATA_COMPONENT, TodoItemStatus
from homeassistant.components.todo.entity import TodoItem
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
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
from custom_components.coop_dk.todo import CoopSharedList

pytest_plugins = ["coop_fixtures"]

ENTITY = "todo.coop_shared_list"
ITEMS = f"{LIST_PATH}/1001/items"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


@pytest.fixture
async def entry(hass: HomeAssistant, ha_http: Any, fake: FakeCoop) -> MockConfigEntry:
    fake.lists[1001].items[2003] = FakeItem(2003, "Testæg", amount=6)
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


def changes(fake: FakeCoop) -> list[tuple[str, str]]:
    """What reached the fake, without reads."""
    return [(r.method, r.path) for r in fake.requests if r.method != "GET"]


async def items(hass: HomeAssistant) -> list[dict[str, Any]]:
    response = await hass.services.async_call(
        "todo", "get_items", {}, target={"entity_id": ENTITY}, blocking=True, return_response=True
    )
    assert response is not None
    found: Any = response[ENTITY]
    return list(found["items"])


async def call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(
        "todo", service, data, target={"entity_id": ENTITY}, blocking=True
    )


def entity(hass: HomeAssistant) -> CoopSharedList:
    found = hass.data[DATA_COMPONENT].get_entity(ENTITY)
    assert isinstance(found, CoopSharedList)
    return found


# Reading.


async def test_the_list_as_to_do_items(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await items(hass) == [
        {"uid": "2001", "summary": "Testmælk", "status": "needs_action"},
        {"uid": "2002", "summary": "Opdigtet brød", "status": "completed"},
        {"uid": "2003", "summary": "Testæg", "status": "needs_action", "description": "Antal: 6"},
    ]
    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "2"  # the open items
    assert state.attributes["supported_features"] == 5  # create and update, no delete, no move


async def test_a_failed_read_makes_it_unavailable_until_a_good_one(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    coordinator = entry.runtime_data.coordinator
    fake.fail_with = 503
    await coordinator.async_refresh()
    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "unavailable"
    fake.fail_with = None
    await coordinator.async_refresh()
    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "2"


# Writing.


async def test_add_an_item(hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop) -> None:
    await call(hass, "add_item", item="Testost")
    assert changes(fake) == [("POST", f"{ITEMS}/bulk")]
    assert fake.requests[0].body is not None
    added = [i for i in await items(hass) if i["summary"] == "Testost"]
    assert added == [{"uid": added[0]["uid"], "summary": "Testost", "status": "needs_action"}]
    assert len(fake.sent("GET", ITEMS)) == 1  # the hub's read after the add, nothing more


async def test_tick_marks_as_shopped_and_untick_puts_back(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    await call(hass, "update_item", item="2001", status="completed")
    assert fake.lists[1001].items[2001].state == "Completed"
    assert {"uid": "2001", "summary": "Testmælk", "status": "completed"} in await items(hass)
    await call(hass, "update_item", item="2001", status="needs_action")
    assert fake.lists[1001].items[2001].state == "Normal"
    assert {"uid": "2001", "summary": "Testmælk", "status": "needs_action"} in await items(hass)
    assert len(changes(fake)) == 2


async def test_the_own_name_sent_back_changes_nothing(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    await call(hass, "update_item", item="2001", rename="Testmælk")
    await call(hass, "update_item", item="2001", rename="Testmælk", status="completed")
    assert len(changes(fake)) == 1
    assert fake.lists[1001].items[2001].state == "Completed"


async def test_a_rename_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    with pytest.raises(ServiceValidationError) as raised:
        await call(hass, "update_item", item="2001", rename="Andet navn", status="completed")
    assert raised.value.translation_key == "rename_refused"
    assert changes(fake) == []
    assert fake.lists[1001].items[2001].state == "Normal"


async def test_a_changed_description_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    current = next(i for i in entity(hass).todo_items or [] if i.uid == "2003")
    changed = TodoItem(
        uid=current.uid, summary=current.summary, status=current.status, description="Antal: 2"
    )
    with pytest.raises(ServiceValidationError) as raised:
        await entity(hass).async_update_todo_item(changed)
    assert raised.value.translation_key == "description_refused"
    assert changes(fake) == []


async def test_delete_is_not_offered(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    for service, data in (("remove_item", {"item": "2001"}), ("remove_completed_items", {})):
        with pytest.raises(HomeAssistantError):
            await call(hass, service, **data)
    assert changes(fake) == []


async def test_a_direct_delete_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    """Assist's remove intent calls the entity's delete without checking its features."""
    with pytest.raises(ServiceValidationError) as raised:
        await entity(hass).async_delete_todo_items(["2001"])
    assert raised.value.translation_key == "delete_refused"
    assert changes(fake) == []
    assert 2001 in fake.lists[1001].items


async def test_an_item_gone_from_the_list_is_refused(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    """Removed in the app since the last read: Coop answers that it is not there."""
    del fake.lists[1001].items[2001]
    with pytest.raises(HomeAssistantError) as raised:
        await call(hass, "update_item", item="2001", status="completed")
    assert raised.value.translation_key == "item_not_found"
    assert 2001 not in fake.lists[1001].items


async def test_a_write_while_a_login_is_needed_sends_nothing(
    hass: HomeAssistant, ha_http: Any, fake: FakeCoop
) -> None:
    held = logged_in(fake, expires_in=-1)
    fake.refresh_error = "invalid_grant"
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
    with pytest.raises(HomeAssistantError, match="log in again"):
        await entity(hass).async_create_todo_item(TodoItem(summary="Testost"))
    assert fake.requests == []


async def test_assist_ticks_an_item_with_a_quantity(
    hass: HomeAssistant, entry: MockConfigEntry, fake: FakeCoop
) -> None:
    """Assist's "mark as done" sends the item without its description."""
    await entity(hass).async_update_todo_item(
        TodoItem(uid="2003", summary="Testæg", status=TodoItemStatus.COMPLETED)
    )
    assert fake.lists[1001].items[2003].state == "Completed"
