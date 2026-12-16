"""The coordinators: the shared list, and the last receipt, for Home Assistant's entities.

The list coordinator reads the list once at setup and then once per read interval, through the hub.
Every other read of the list, by an MCP tool or after a write, feeds it too, at no extra call to
Coop. The receipt coordinator reads the last receipt once at setup and then once per receipt
interval. A failed read leaves the entities unavailable until the next read; nothing is retried
sooner.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DEFAULT_READ_INTERVAL,
    DEFAULT_RECEIPT_INTERVAL,
    DOMAIN,
    OPT_READ_INTERVAL,
    OPT_RECEIPT_INTERVAL,
)
from .coop_client import CoopError, Item, ParsedReceipt, UnparsedReceipt
from .hub import Hub, HubError, LoginNeeded

_LOGGER = logging.getLogger(__name__)


def read_interval(options: Any) -> timedelta:
    """The read interval the options ask for, in minutes."""
    return timedelta(minutes=int(options.get(OPT_READ_INTERVAL, DEFAULT_READ_INTERVAL)))


def receipt_interval(options: Any) -> timedelta:
    """The receipt interval the options ask for, in hours."""
    return timedelta(hours=int(options.get(OPT_RECEIPT_INTERVAL, DEFAULT_RECEIPT_INTERVAL)))


def _update_failed(what: str, err: HubError | CoopError) -> UpdateFailed:
    # The client's error messages carry no token, code or pasted address (their module says so),
    # so the message can say which failure it was, after the class that names its kind.
    return UpdateFailed(f"Could not read the Coop {what} ({type(err).__name__}: {err})")


class CoopCoordinator(DataUpdateCoordinator[list[Item]]):
    """The list's items, as last read from Coop."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, hub: Hub) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=read_interval(entry.options),
        )
        self.hub = hub
        self._own_read = False
        self._stop_listening = hub.add_list_listener(self._list_was_read)

    @callback
    def _list_was_read(self, items: list[Item]) -> None:
        # The coordinator's own read returns its items instead.
        if not self._own_read:
            self.async_set_updated_data(items)

    async def _async_update_data(self) -> list[Item]:
        self._own_read = True
        try:
            return await self.hub.get_list()
        except LoginNeeded as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except (HubError, CoopError) as err:
            raise _update_failed("list", err) from err
        finally:
            self._own_read = False

    @callback
    def async_stop(self) -> None:
        """Stop listening to the hub; the entry is unloading."""
        self._stop_listening()


type LastReceipt = ParsedReceipt | UnparsedReceipt | None


class CoopReceiptCoordinator(DataUpdateCoordinator[LastReceipt]):
    """The newest receipt, as last read from Coop; None when there is none."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, hub: Hub) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} last receipt",
            update_interval=receipt_interval(entry.options),
        )
        self.hub = hub

    async def _async_update_data(self) -> LastReceipt:
        try:
            return await self.hub.last_receipt()
        except LoginNeeded as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except (HubError, CoopError) as err:
            raise _update_failed("receipts", err) from err


@dataclass
class CoopRuntime:
    """What a loaded entry holds."""

    hub: Hub
    coordinator: CoopCoordinator
    receipt_coordinator: CoopReceiptCoordinator
