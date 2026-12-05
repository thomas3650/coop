"""The Coop integration: the shared shopping list and the receipts, for agents, over MCP."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CONFIG_URL,
    CONF_EXPIRES_AT,
    CONF_LIST_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from .coop_client import Tokens
from .hub import Hub
from .mcp import CoopMcpView

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

type CoopConfigEntry = ConfigEntry[Hub]


def tokens_data(tokens: Tokens) -> dict[str, str | float]:
    """The entry data that holds a session's tokens."""
    return {
        CONF_ACCESS_TOKEN: tokens.access_token,
        CONF_REFRESH_TOKEN: tokens.refresh_token,
        CONF_EXPIRES_AT: tokens.expires_at,
    }


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the MCP endpoint, once. It answers 404 while no entry with an MCP token is loaded,
    since Home Assistant cannot take a view away again."""
    hass.http.register_view(CoopMcpView())
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CoopConfigEntry) -> bool:
    """Make the hub. Nothing is sent to Coop here: the first agent's call does that."""

    async def store_tokens(tokens: Tokens) -> None:
        hass.config_entries.async_update_entry(entry, data={**entry.data, **tokens_data(tokens)})

    def login_needed() -> None:
        entry.async_start_reauth(hass)

    data = entry.data
    entry.runtime_data = Hub(
        async_get_clientsession(hass),
        data[CONF_CONFIG_URL],
        Tokens(
            access_token=data[CONF_ACCESS_TOKEN],
            refresh_token=data[CONF_REFRESH_TOKEN],
            expires_at=data[CONF_EXPIRES_AT],
        ),
        data[CONF_LIST_ID],
        store_tokens=store_tokens,
        on_login_needed=login_needed,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CoopConfigEntry) -> bool:
    """Drop the hub; the endpoint answers 404 until an entry is loaded again."""
    return True
