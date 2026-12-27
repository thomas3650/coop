"""One authorized call to a Coop service, with the session's token and one retry after a 401."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from . import _http
from .errors import NotFound, TemporaryFailure
from .session import CoopSession

# The only methods the client sends to a Coop service. Coop's call that removes a list item is a
# DELETE, so leaving DELETE out keeps every module of the client off it.
ALLOWED_METHODS = frozenset({"GET", "POST", "PUT"})

_LOGGER = logging.getLogger(__name__)


async def send(
    http: aiohttp.ClientSession,
    session: CoopSession,
    method: str,
    url: str,
    *,
    params: dict[str, str] | None = None,
    json_body: Any = None,
    limit: int = _http.MAX_BODY,
) -> bytes:
    """Send one call and return the body of its 2xx answer.

    A 401 asks the session for a new token once and sends the call once more; a second 401 is a
    TemporaryFailure. 404 is NotFound; anything else that is not 2xx is a TemporaryFailure.
    """
    if method not in ALLOWED_METHODS:
        raise ValueError("the client sends only GET, POST and PUT to Coop")
    token = await session.access_token()
    status, body = await _send_once(http, method, url, token, params, json_body, limit)
    if status == 401:
        # The session refreshes before the access token's expiry has passed, so a 401 means Coop
        # turned down a token the client still held valid; the log names the service only.
        _LOGGER.warning(
            "Coop's %s answered 401; asking for a new access token", urlsplit(url).hostname
        )
        token = await session.refresh_after_401(token)
        status, body = await _send_once(http, method, url, token, params, json_body, limit)
    if 200 <= status < 300:
        session.token_accepted()
        return body
    if status == 404:
        raise NotFound("Coop no longer has that list or item")
    raise TemporaryFailure(f"Coop answered {status}")


async def _send_once(
    http: aiohttp.ClientSession,
    method: str,
    url: str,
    token: str,
    params: dict[str, str] | None,
    json_body: Any,
    limit: int,
) -> tuple[int, bytes]:
    headers = {**_http.app_headers(), "Authorization": f"Bearer {token}"}
    try:
        async with http.request(
            method, url, headers=headers, params=params, json=json_body, timeout=_http.TIMEOUT
        ) as response:
            if not 200 <= response.status < 300:
                return response.status, b""
            return response.status, await _http.read_capped(response, limit)
    except _http.TRANSPORT_ERRORS as err:
        raise TemporaryFailure(f"could not reach Coop: {type(err).__name__}") from None
