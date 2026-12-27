"""The tokens of one Coop login, and reading them from the token endpoint's answer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import TemporaryFailure

# Seconds from one refresh to the next, while the access token is still good. Coop's refresh token
# does not outlive the access token's seven days, so a refresh that waits for the access token to
# expire comes too late.
REFRESH_AFTER = 24 * 3600


@dataclass(frozen=True)
class Tokens:
    """A session's tokens, and when to refresh them. Times are in seconds since the epoch.

    `expires_at` is the access token's expiry; `refresh_at` is when the next early refresh is due.
    The refresh token is use-once: whoever holds a new one stores it before anything else is sent.
    `refresh_refused` is kept with the tokens, so a refused refresh token is not sent again after
    a restart while the access token is still in use.
    """

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float
    refresh_at: float
    refresh_refused: bool = False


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
    return Tokens(
        access_token=access,
        refresh_token=refresh,
        expires_at=now + expires_in,
        refresh_at=now + REFRESH_AFTER,
    )
