"""The shared list as a to-do entity.

An open item is `needs_action`; an item in Indkøbte varer is `completed`. Adding, ticking and
unticking go to Coop through the hub. Nothing is ever deleted: the entity does not advertise delete,
and refuses one if it is called anyway, as Assist's remove intent does.
"""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.components.todo.const import TodoItemStatus, TodoListEntityFeature
from homeassistant.components.todo.entity import TodoItem, TodoListEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CoopConfigEntry
from .const import DOMAIN
from .coop_client import CoopError, Item, NotFound
from .coordinator import CoopCoordinator
from .entity import CoopEntity
from .hub import HubError, LoginNeeded


def quantity_text(item: Item) -> str | None:
    """`Antal: N` for an item whose quantity is above 1; Coop's own word, as in the app."""
    if item.amount <= 1:
        return None
    amount = item.amount
    shown = str(int(amount)) if float(amount).is_integer() else str(amount)
    return f"Antal: {shown}"


def todo_item(item: Item) -> TodoItem:
    return TodoItem(
        uid=str(item.id),
        summary=item.name,
        status=TodoItemStatus.COMPLETED if item.shopped else TodoItemStatus.NEEDS_ACTION,
        description=quantity_text(item),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoopConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CoopSharedList(entry.runtime_data.coordinator)])


class CoopSharedList(CoopEntity[CoopCoordinator], TodoListEntity):
    """The family's shared list."""

    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.UPDATE_TODO_ITEM
    )

    def __init__(self, coordinator: CoopCoordinator) -> None:
        super().__init__(coordinator, "shared_list")

    @property
    def todo_items(self) -> list[TodoItem] | None:
        if self.coordinator.data is None:
            return None
        return [todo_item(item) for item in self.coordinator.data]

    def _known(self, uid: str | None) -> Item:
        for item in self.coordinator.data or []:
            if str(item.id) == uid:
                return item
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="item_not_found")

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Add the item with quantity 1, as the MCP tool does."""
        await self._send(self.coordinator.hub.add_items([item.summary or ""]))

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Tick or untick. A changed name or description is refused, and nothing is sent; the item's
        own name and description sent back unchanged, as some cards do on save, are no change, and
        so is no description at all, as Assist's "mark as done" sends."""
        known = self._known(item.uid)
        if item.summary != known.name:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="rename_refused"
            )
        if item.description is not None and item.description != quantity_text(known):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="description_refused"
            )
        ticked = item.status == TodoItemStatus.COMPLETED
        if ticked == known.shopped:
            return
        hub = self.coordinator.hub
        await self._send(hub.mark_as_shopped(known.id) if ticked else hub.put_back(known.id))

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Never: the family's items are not deleted from Home Assistant. Assist's remove intent
        calls this without checking the features the entity advertises."""
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="delete_refused")

    async def _send(self, operation: Awaitable[object]) -> None:
        # Each write's own read reaches the coordinator through the hub's list listener.
        try:
            await operation
        except LoginNeeded as err:
            raise HomeAssistantError(str(err)) from err
        except NotFound as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="item_not_found"
            ) from err
        except HubError as err:
            raise HomeAssistantError(str(err)) from err
        except CoopError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="coop_failed"
            ) from err
