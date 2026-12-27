"""The Coop integration: the shared shopping list in Home Assistant, and the list and the receipts
for agents, over MCP."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from . import const
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_LIST_ID,
    CONF_LOGIN_REFUSED,
    CONF_REFRESH_AT,
    CONF_REFRESH_REFUSED,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from .coop_client import Tokens
from .coordinator import (
    CoopCoordinator,
    CoopReceiptCoordinator,
    CoopRuntime,
    read_interval,
    receipt_interval,
)
from .hub import Hub
from .mcp import CoopMcpView
from .services import async_setup_services

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

type CoopConfigEntry = ConfigEntry[CoopRuntime]

PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.TODO]

# An entry made before version 0.4.2 does not say when to refresh: a day after its login, which
# was seven days, the access token's lifetime, before its expiry.
_REFRESH_BEFORE_EXPIRY = 6 * 24 * 3600


def tokens_data(tokens: Tokens) -> dict[str, str | float]:
    """The entry data that holds a session's tokens."""
    return {
        CONF_ACCESS_TOKEN: tokens.access_token,
        CONF_REFRESH_TOKEN: tokens.refresh_token,
        CONF_EXPIRES_AT: tokens.expires_at,
        CONF_REFRESH_AT: tokens.refresh_at,
        CONF_REFRESH_REFUSED: tokens.refresh_refused,
    }


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the MCP endpoint and the get_receipts action, once. The endpoint answers 404 while
    no entry with an MCP token is loaded, since Home Assistant cannot take a view away again; the
    action is refused while no entry is loaded."""
    hass.http.register_view(CoopMcpView())
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CoopConfigEntry) -> bool:
    """Make the hub and the coordinators, and read the list and the last receipt once for the
    entities.

    A failed first read leaves the entry loaded and the entities unavailable until the next read;
    raising here instead would have Home Assistant retry the setup on its own. An entry whose
    login has ended gives a hub that sends nothing: its first reads fail and Home Assistant
    opens the re-login.
    """

    async def store_tokens(tokens: Tokens) -> None:
        hass.config_entries.async_update_entry(entry, data={**entry.data, **tokens_data(tokens)})

    def login_needed() -> None:
        # Kept in the entry, so a restart or reload does not send the refused token again.
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_LOGIN_REFUSED: True})
        entry.async_start_reauth(hass)

    data = entry.data
    hub = Hub(
        async_get_clientsession(hass),
        const.CONFIG_URL,
        Tokens(
            access_token=data[CONF_ACCESS_TOKEN],
            refresh_token=data[CONF_REFRESH_TOKEN],
            expires_at=data[CONF_EXPIRES_AT],
            refresh_at=data.get(CONF_REFRESH_AT, data[CONF_EXPIRES_AT] - _REFRESH_BEFORE_EXPIRY),
            refresh_refused=data.get(CONF_REFRESH_REFUSED, False),
        ),
        data[CONF_LIST_ID],
        store_tokens=store_tokens,
        on_login_needed=login_needed,
        login_needed=data.get(CONF_LOGIN_REFUSED, False),
    )
    coordinator = CoopCoordinator(hass, entry, hub)
    receipt_coordinator = CoopReceiptCoordinator(hass, entry, hub)
    entry.runtime_data = CoopRuntime(hub, coordinator, receipt_coordinator)
    await coordinator.async_refresh()
    await receipt_coordinator.async_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    return True


async def _options_changed(hass: HomeAssistant, entry: CoopConfigEntry) -> None:
    """A new read or receipt interval takes effect without a reload, so it costs no read."""
    entry.runtime_data.coordinator.update_interval = read_interval(entry.options)
    entry.runtime_data.receipt_coordinator.update_interval = receipt_interval(entry.options)


async def async_unload_entry(hass: HomeAssistant, entry: CoopConfigEntry) -> bool:
    """Drop the hub and the entities; the endpoint answers 404 until an entry is loaded again."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.coordinator.async_stop()
    return unloaded
