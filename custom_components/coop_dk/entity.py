"""What the integration's entities share: the one device, "Coop"."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN


class CoopEntity[C: DataUpdateCoordinator[Any]](CoordinatorEntity[C]):
    """An entity on the Coop device, fed by one of the coordinators."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: C, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        assert entry is not None  # noqa: S101 - the coordinator is always made with its entry
        entry_id = entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Coop",
            manufacturer="Coop",
            entry_type=DeviceEntryType.SERVICE,
        )
