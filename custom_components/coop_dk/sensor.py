"""The Last receipt sensor: the owner's newest receipt, for dashboards and scripts.

Its state is the purchase time. Its attributes are the store, the total and, for a parsed receipt,
the lines; an unparsed receipt has no lines. The lines are left out of the recorder; the history
keeps the state and every other attribute.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CoopConfigEntry
from .coop_client import ParsedReceipt
from .coordinator import CoopReceiptCoordinator
from .entity import CoopEntity
from .tools import kroner


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoopConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CoopLastReceipt(entry.runtime_data.receipt_coordinator)])


def _amount(prefix: str, ore: int) -> dict[str, Any]:
    return {f"{prefix}_ore": ore, f"{prefix}_kroner": kroner(ore)}


class CoopLastReceipt(CoopEntity[CoopReceiptCoordinator], SensorEntity):
    """The newest receipt: when, where, the total and what was bought."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    # A receipt's lines would fill the history with every purchase; they stay in the state only.
    _unrecorded_attributes = frozenset({"lines"})

    def __init__(self, coordinator: CoopReceiptCoordinator) -> None:
        super().__init__(coordinator, "last_receipt")

    @property
    def native_value(self) -> datetime | None:
        found = self.coordinator.data
        return None if found is None else found.purchased_at

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        found = self.coordinator.data
        if found is None:
            return None
        head = {
            "store_name": found.store_name,
            **_amount("total", found.total_ore),
        }
        if not isinstance(found, ParsedReceipt):
            return {**head, "parsed": False}
        attributes: dict[str, Any] = {
            **head,
            "parsed": True,
            "line_count": len(found.lines),
            "lines": [
                {
                    "text": line.text,
                    "quantity": line.quantity,
                    **_amount("line_total", line.line_total_ore),
                    "discounts": [
                        {"label": d.label, **_amount("amount", d.amount_ore)}
                        for d in line.discounts
                    ],
                }
                for line in found.lines
            ],
        }
        if found.warning is not None:
            attributes["warning"] = found.warning
        return attributes
