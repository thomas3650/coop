"""The shared list as a to-do entity.

An open item is `needs_action`; an item in Indkøbte varer is `completed`. Adding, ticking and
unticking go to Coop through the hub. Nothing is ever deleted: the entity does not advertise delete,
and refuses one if it is called anyway, as Assist's remove intent does.
"""

from __future__ import annotations

from homeassistant.components.todo.const import TodoItemStatus, TodoListEntityFeature
from homeassistant.components.todo.entity import TodoItem, TodoListEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CoopConfigEntry
from .coop_client import Item
from .coordinator import CoopCoordinator
from .entity import CoopEntity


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


class CoopSharedList(CoopEntity, TodoListEntity):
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
