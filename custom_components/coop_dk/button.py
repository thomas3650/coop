"""The refresh button: reads the shared list at once, since the to-do card has no refresh of its own.

Home Assistant's own cool-down for a requested refresh keeps it to one read per 10 seconds: a press
reads at once, and further presses within the cool-down share one read at its end.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CoopConfigEntry
from .coordinator import CoopCoordinator
from .entity import CoopEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoopConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CoopRefreshList(entry.runtime_data.coordinator)])


class CoopRefreshList(CoopEntity[CoopCoordinator], ButtonEntity):
    """Read the shared list now."""

    def __init__(self, coordinator: CoopCoordinator) -> None:
        super().__init__(coordinator, "refresh_list")

    @property
    def available(self) -> bool:
        # Pressable after a failed read too: that is when the owner wants to try again.
        return True

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
