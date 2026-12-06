"""The `coop_dk.get_receipts` action: the owner's receipts for scripts and Assist.

It answers with the same dictionaries as the MCP tools, through the same input checks, and calls
Coop only through the hub: the latest 25 is one list page, `since` walks back page by page and
never reads a receipt's own page, and `receipt_id` reads one receipt.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import probatio
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .coop_client import CoopError
from .hub import Hub, HubError, Refused
from .tools import BadInput, get_receipt, list_receipts

SERVICE_GET_RECEIPTS = "get_receipts"
ATTR_SINCE = "since"
ATTR_RECEIPT_ID = "receipt_id"


def _since_text(value: Any) -> str:
    """A date as text: a script's unquoted `2026-11-01` arrives as a date. Its shape and that it
    is not after today are checked with the MCP tool's own check."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return value
    raise probatio.Invalid("since must be a date, YYYY-MM-DD")


GET_RECEIPTS_SCHEMA = probatio.All(
    probatio.Schema(
        {
            probatio.Optional(ATTR_SINCE): _since_text,
            probatio.Optional(ATTR_RECEIPT_ID): str,
        }
    ),
    cv.has_at_most_one_key(ATTR_SINCE, ATTR_RECEIPT_ID),
)


def _hub(hass: HomeAssistant) -> Hub:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    hub: Hub = entries[0].runtime_data.hub
    return hub


async def _get_receipts(call: ServiceCall) -> ServiceResponse:
    hub = _hub(call.hass)
    try:
        if ATTR_RECEIPT_ID in call.data:
            return await get_receipt(hub, {"receipt_id": call.data[ATTR_RECEIPT_ID]})
        return await list_receipts(hub, dict(call.data))
    except BadInput as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_input",
            translation_placeholders={"reason": str(err)},
        ) from err
    except Refused as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="receipt_not_found"
        ) from err
    except HubError as err:
        raise HomeAssistantError(str(err)) from err
    except CoopError as err:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="coop_failed") from err


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the action, once, whether or not an entry is loaded."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_RECEIPTS,
        _get_receipts,
        schema=GET_RECEIPTS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
