"""The refresh button: reads the shared list and the last receipt at once, since neither the to-do
card nor the sensor has a refresh of its own.

Home Assistant's own cool-down for a requested refresh keeps each to one read per 10 seconds: a
press reads at once, and further presses within the cool-down share one read at its end.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CoopConfigEntry
from .coordinator import CoopCoordinator, CoopReceiptCoordinator
from .entity import CoopEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoopConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities([CoopRefreshList(runtime.coordinator, runtime.receipt_coordinator)])


class CoopRefreshList(CoopEntity[CoopCoordinator], ButtonEntity):
    """Read the shared list and the last receipt now. Its name and entity id stay "Refresh list",
    which dashboards already use."""

    def __init__(
        self, coordinator: CoopCoordinator, receipt_coordinator: CoopReceiptCoordinator
    ) -> None:
        super().__init__(coordinator, "refresh_list")
        self._receipt_coordinator = receipt_coordinator

    @property
    def available(self) -> bool:
        # Pressable after a failed read too: that is when the owner wants to try again.
        return True

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
        await self._receipt_coordinator.async_request_refresh()
