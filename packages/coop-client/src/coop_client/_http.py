"""What every request to Coop shares: the app's headers, the timeout, a capped read, and the
mapping of transport failures to the client's errors."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

from coop_client.errors import TemporaryFailure

# The agent the Coop app's HTTP stack sends, as the emulator's capture showed it. Sent on every
# request, so Coop sees the app's shape rather than the caller's shared session's own agent.
USER_AGENT = "Dalvik/2.1.0 (Linux; U; Android 14; sdk_gphone64_arm64 Build/UE1A.230829.050)"
ACCEPT_LANGUAGE = "da-DK"
TIMEOUT = aiohttp.ClientTimeout(total=30)
# No answer the client reads is near this size; a larger one is refused rather than read.
MAX_BODY = 1_000_000

TRANSPORT_ERRORS = (aiohttp.ClientError, TimeoutError)


def app_headers() -> dict[str, str]:
    """The headers the app sends on every call."""
    return {"User-Agent": USER_AGENT, "Accept-Language": ACCEPT_LANGUAGE}


async def read_capped(response: aiohttp.ClientResponse, limit: int = MAX_BODY) -> bytes:
    """The body, or TemporaryFailure if it is larger than `limit` bytes.

    A declared length over the limit is refused unread. The decoded stream is also counted as it
    is read, since a compressed answer declares only its compressed length.
    """
    declared = response.content_length
    if declared is not None and declared > limit:
        raise TemporaryFailure("Coop's answer is larger than the client accepts")
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await response.content.read(limit + 1 - size)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise TemporaryFailure("Coop's answer is larger than the client accepts")
        chunks.append(chunk)
    return b"".join(chunks)


def parse_json(body: bytes) -> Any:
    """The JSON in `body`, or TemporaryFailure."""
    try:
        return json.loads(body)
    except ValueError:
        raise TemporaryFailure("Coop answered something that is not JSON") from None


async def post_form(http: aiohttp.ClientSession, url: str, form: dict[str, str]) -> tuple[int, Any]:
    """POST a form to a token endpoint; the status and the answer's JSON (None if not JSON).

    Transport failures become TemporaryFailure. The form holds secrets, so no message here
    carries it.
    """
    try:
        async with http.post(url, data=form, headers=app_headers(), timeout=TIMEOUT) as response:
            body = await read_capped(response)
            status = response.status
    except TRANSPORT_ERRORS as err:
        raise TemporaryFailure(
            f"could not reach Coop's token endpoint: {type(err).__name__}"
        ) from None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None
