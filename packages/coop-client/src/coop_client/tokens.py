"""The tokens of one Coop login, and reading them from the token endpoint's answer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from coop_client.errors import TemporaryFailure


@dataclass(frozen=True)
class Tokens:
    """A session's tokens. `expires_at` is the access token's expiry, in seconds since the epoch.

    The refresh token is use-once: whoever holds a new one stores it before anything else is sent.
    """

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float


def tokens_from_answer(
    answer: Any, now: float, previous_refresh_token: str | None = None
) -> Tokens:
    """Read a 200 answer of the token endpoint.

    An answer without a refresh token keeps `previous_refresh_token`, when one is given. Anything
    malformed is TemporaryFailure; the message names no value.
    """
    if not isinstance(answer, dict):
        raise TemporaryFailure("the token endpoint answered something unrecognised")
    access = answer.get("access_token")
    refresh = answer.get("refresh_token", previous_refresh_token)
    expires_in = answer.get("expires_in")
    if (
        not isinstance(access, str)
        or not access
        or not isinstance(refresh, str)
        or not refresh
        or isinstance(expires_in, bool)
        or not isinstance(expires_in, int)
        or expires_in <= 0
    ):
        raise TemporaryFailure("the token endpoint answered something unrecognised")
    return Tokens(access_token=access, refresh_token=refresh, expires_at=now + expires_in)
