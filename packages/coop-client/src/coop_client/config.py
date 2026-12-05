"""The remote configuration: where the login and the shared list live, fetched as the app does."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from coop_client import _http
from coop_client.errors import TemporaryFailure

DEFAULT_URL = "https://api.coopdk.lobyco.net/appconfig/v1/AppConfiguration"

# The scope and audiences the app's own authorize request asked for in the 2026-12-05 capture,
# which the desktop login repeated. The remote configuration lists audiences per service only, so
# these are the app's, not derived from it. `adobe_mc`, an analytics id, is left out.
SCOPE = "co2 eventlog shopping-list device-consent offline_access openid legacy-low-security"
AUDIENCES: tuple[str, ...] = (
    "https://api.coopdk.lobyco.net/banner",
    "https://api.coopdk.lobyco.net/co2",
    "https://api.coopdk.lobyco.net/dataplatform-api",
    "https://admin.coopdk.lobyco.net/eventlog-api",
    "https://api.coopdk.lobyco.net/feed",
    "https://api.coopdk.lobyco.net/feedback",
    "https://api.coopdk.lobyco.net/game",
    "https://api.coopdk.lobyco.net/promotion",
    "https://api.coopdk.lobyco.net/prompt",
    "https://api.coopdk.lobyco.net/push",
    "https://api.coopdk.lobyco.net/receipts",
    "https://api.coopdk.lobyco.net/shopping-list",
    "https://api.coopdk.lobyco.net/store",
    "https://api.coopdk.lobyco.net/device-consent",
    "https://api.coopdk.lobyco.net/adform",
    "https://api.coopdk.lobyco.net/recipe-integration",
)

# The receipts live on the shopping list's host, under this path. The remote configuration as
# captured shows no entry for them, so the base is the shopping list's origin plus this path.
RECEIPTS_PATH = "/receipt-integration/coopdk/mobile-app/"

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class RemoteConfiguration:
    """What the login and the calls need from the remote configuration."""

    authorization_endpoint: str
    token_endpoint: str
    client_id: str
    redirect_uri: str
    shopping_list_base_url: str
    receipts_base_url: str
    scope: str = SCOPE
    audiences: tuple[str, ...] = AUDIENCES


def _get(node: Any, *path: str | int) -> Any:
    for key in path:
        try:
            node = node[key]
        except KeyError, IndexError, TypeError:
            raise TemporaryFailure(
                "the remote configuration lacks a part the client needs"
            ) from None
    return node


def _text(node: Any, *path: str | int) -> str:
    value = _get(node, *path)
    if not isinstance(value, str) or not value:
        raise TemporaryFailure("the remote configuration lacks a part the client needs")
    return value


def _endpoint(node: Any, *path: str | int) -> str:
    """An absolute https URL; plain http only on loopback, where the fake Coop runs."""
    url = _text(node, *path)
    parts = urlsplit(url)
    if not parts.hostname or not (
        parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK)
    ):
        raise TemporaryFailure("the remote configuration holds an address the client refuses")
    return url


def parse_remote_configuration(payload: Any) -> RemoteConfiguration:
    """Parse the remote configuration's JSON; any part missing or malformed is TemporaryFailure."""
    oidc = _get(payload, "data", "oidc")
    list_base = _endpoint(payload, "data", "endpoints", "shoppingListV2", "baseUrl")
    origin = urlsplit(list_base)
    return RemoteConfiguration(
        authorization_endpoint=_endpoint(oidc, "configuration", "authorizationEndpoint"),
        token_endpoint=_endpoint(oidc, "configuration", "tokenEndpoint"),
        client_id=_text(oidc, "client", "clientId"),
        redirect_uri=_endpoint(oidc, "client", "redirectUris", 0),
        shopping_list_base_url=list_base.rstrip("/") + "/",
        receipts_base_url=f"{origin.scheme}://{origin.netloc}{RECEIPTS_PATH}",
    )


async def fetch_remote_configuration(
    http: aiohttp.ClientSession, url: str = DEFAULT_URL
) -> RemoteConfiguration:
    """Fetch and parse the remote configuration, as the app does at each start: no token."""
    headers = {**_http.app_headers(), "X-ActionName": "AppConfiguration"}
    try:
        async with http.get(url, headers=headers, timeout=_http.TIMEOUT) as response:
            body = await _http.read_capped(response)
            status = response.status
    except _http.TRANSPORT_ERRORS as err:
        raise TemporaryFailure(
            f"could not reach the remote configuration: {type(err).__name__}"
        ) from None
    if status != 200:
        raise TemporaryFailure(f"the remote configuration answered {status}")
    return parse_remote_configuration(_http.parse_json(body))
