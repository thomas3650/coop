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

# The longest error text from Coop that is logged; the answer is untrusted. Long enough for Ory's
# generic invalid_grant text, about 230 characters, and a reason appended to it.
_LOGGED_TEXT = 500
# The most keys of an unreadable answer that are logged.
_LOGGED_KEYS = 20
# The fields of the token endpoint's error answer that are logged. Ory may put the specific reason
# (expired, already used, not found) in `error_hint` or `error_debug` rather than in the generic
# `error_description`.
_LOGGED_FIELDS = ("error", "error_description", "error_hint", "error_debug")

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
        try:
            status, answer = await _http.post_form(self._http, self._config.token_endpoint, form)
        except TemporaryFailure as err:
            _LOGGER.warning("The Coop refresh failed for now: %s", err)
            raise
        if status == 200:
            try:
                new = tokens_from_answer(answer, self._clock(), old.refresh_token)
            except TemporaryFailure:
                await self._keep_rotated_refresh_token(old, answer)
                raise
            # The old refresh token is spent once Coop has answered, so the session holds the new
            # one even if storing it fails below.
            self._tokens = new
            await self._store(new)
            _LOGGER.info("The Coop session was refreshed and the new tokens were stored")
            return new.access_token
        details = _error_details(answer)
        if status == 401 or (status == 400 and details.get("error") in _REFUSALS):
            self._refused = True
            _LOGGER.warning("Coop refused the refresh token: status %s, %r", status, details)
            raise RefreshRefused("Coop refused the refresh token; log in again")
        _LOGGER.warning("The Coop refresh failed for now: status %s, %r", status, details)
        raise TemporaryFailure(f"the refresh answered {status}")

    async def _keep_rotated_refresh_token(self, old: Tokens, answer: object) -> None:
        """After a 200 the client could not read: keep a new refresh token if the answer has one.

        Coop may already have spent the old refresh token, so dropping a new one would end the
        session at the next refresh. The access token is marked expired, so the next call
        refreshes with the new refresh token.
        """
        _LOGGER.warning(
            "The Coop refresh answered 200 with something the client cannot read: %r",
            _answer_shape(answer),
        )
        refresh = answer.get("refresh_token") if isinstance(answer, dict) else None
        if not isinstance(refresh, str) or not refresh or refresh == old.refresh_token:
            return
        kept = Tokens(access_token=old.access_token, refresh_token=refresh, expires_at=0.0)
        self._tokens = kept
        await self._store(kept)
        _LOGGER.warning("The new Coop refresh token from that answer was kept and stored")

    async def _store(self, tokens: Tokens) -> None:
        try:
            await self._on_tokens(tokens)
        except Exception:
            _LOGGER.exception("The new Coop tokens could not be stored")
            raise


def _error_details(answer: object) -> dict[str, str]:
    """The text fields of the token endpoint's error answer that are logged, each cut short."""
    if not isinstance(answer, dict):
        return {}
    return {
        key: value[:_LOGGED_TEXT]
        for key in _LOGGED_FIELDS
        if isinstance(value := answer.get(key), str)
    }


def _answer_shape(answer: object) -> dict[str, str] | str:
    """The keys of an answer and the type of each value, for the log; it may hold tokens, so no
    value is logged."""
    if not isinstance(answer, dict):
        return type(answer).__name__
    keys = list(answer)[:_LOGGED_KEYS]
    return {str(key)[:_LOGGED_TEXT]: type(answer[key]).__name__ for key in keys}
