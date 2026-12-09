"""The Coop session: holds the tokens and refreshes them, never more than the app would.

A refresh happens only when the access token has expired, or after a call answered 401. One
refresh runs at a time; callers that arrive meanwhile wait for it and get its token. Every new set
of tokens is handed to `on_tokens`, and awaited, before any caller gets the new access token, so
the caller has stored the new refresh token before anything else is sent. A refused refresh ends
the session: nothing more is sent, and the owner logs in again. The session never starts a login.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import aiohttp

from . import _http
from .config import RemoteConfiguration
from .errors import RefreshRefused, TemporaryFailure
from .tokens import Tokens, tokens_from_answer

_LOGGER = logging.getLogger(__name__)

# The longest error text from Coop that is logged; the answer is untrusted.
_LOGGED_TEXT = 200

# The token endpoint's errors that mean the refresh token is no longer good.
_REFUSALS = frozenset({"invalid_grant", "token_inactive"})


class CoopSession:
    """Hands out a valid access token, refreshing it when it must."""

    def __init__(
        self,
        http: aiohttp.ClientSession,
        config: RemoteConfiguration,
        tokens: Tokens,
        on_tokens: Callable[[Tokens], Awaitable[None]],
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._http = http
        self._config = config
        self._tokens = tokens
        self._on_tokens = on_tokens
        self._clock = clock
        self._lock = asyncio.Lock()
        self._refused = False

    def __repr__(self) -> str:
        return f"CoopSession(expires_at={self._tokens.expires_at!r}, refused={self._refused!r})"

    @property
    def tokens(self) -> Tokens:
        """The tokens the session holds now."""
        return self._tokens

    async def access_token(self) -> str:
        """A valid access token, refreshed first if it has expired."""
        async with self._lock:
            self._check_not_refused()
            if self._clock() < self._tokens.expires_at:
                return self._tokens.access_token
            return await self._refresh()

    async def refresh_after_401(self, stale_token: str) -> str:
        """After a call with `stale_token` answered 401: a new access token.

        Refreshes once, unless another caller already replaced that token; then its replacement
        is returned and nothing is sent.
        """
        async with self._lock:
            self._check_not_refused()
            if self._tokens.access_token != stale_token:
                return self._tokens.access_token
            return await self._refresh()

    def _check_not_refused(self) -> None:
        if self._refused:
            raise RefreshRefused("Coop refused the refresh token; log in again")

    async def _refresh(self) -> str:
        """Refresh, with the lock held, and hand the new tokens to `on_tokens` before returning."""
        old = self._tokens
        _LOGGER.debug(
            "Refreshing the Coop session; the access token expired %.0f seconds ago",
            self._clock() - old.expires_at,
        )
        form = {
            "grant_type": "refresh_token",
            "refresh_token": old.refresh_token,
            "client_id": self._config.client_id,
        }
        status, answer = await _http.post_form(self._http, self._config.token_endpoint, form)
        if status == 200:
            new = tokens_from_answer(answer, self._clock(), old.refresh_token)
            # The old refresh token is spent once Coop has answered, so the session holds the new
            # one even if storing it fails below.
            self._tokens = new
            try:
                await self._on_tokens(new)
            except Exception:
                _LOGGER.exception("The new Coop tokens could not be stored")
                raise
            _LOGGER.info("The Coop session was refreshed and the new tokens were stored")
            return new.access_token
        error = _answer_text(answer, "error")
        description = _answer_text(answer, "error_description")
        if status == 401 or (status == 400 and error in _REFUSALS):
            self._refused = True
            _LOGGER.warning(
                "Coop refused the refresh token: status %s, error %r, description %r",
                status,
                error,
                description,
            )
            raise RefreshRefused("Coop refused the refresh token; log in again")
        _LOGGER.warning(
            "The Coop refresh failed for now: status %s, error %r, description %r",
            status,
            error,
            description,
        )
        raise TemporaryFailure(f"the refresh answered {status}")


def _answer_text(answer: object, key: str) -> str | None:
    """A short text field of the token endpoint's answer, for the log; None if there is none."""
    value = answer.get(key) if isinstance(answer, dict) else None
    return value[:_LOGGED_TEXT] if isinstance(value, str) else None
