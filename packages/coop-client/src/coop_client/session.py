"""The Coop session: holds the tokens and refreshes them.

A refresh happens when a caller asks for the access token and the last refresh is a day old, or
the access token has expired, and after a call answered 401. The daily one is early on purpose,
which the app does not do: Coop's refresh token does not outlive the access token. A failed early
refresh leaves the access token in use.

One refresh runs at a time; callers that arrive meanwhile wait for it and get its token. Every new
set of tokens is handed to `on_tokens`, and awaited, before any caller gets the new access token,
so the caller has stored the new refresh token before anything else is sent.

A refused refresh token is never sent again. The session goes on with its access token until that
expires, or until Coop has answered it with 401 for `UNAUTHORIZED_GRACE`; then the session has
ended, nothing more is sent, and the owner logs in again. The session never starts a login.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace

import aiohttp

from . import _http
from .config import RemoteConfiguration
from .errors import RefreshRefused, TemporaryFailure
from .tokens import REFRESH_AFTER, Tokens, tokens_from_answer

_LOGGER = logging.getLogger(__name__)

# Seconds an unexpired access token may go on being answered 401, once its refresh is refused,
# before the session has ended. Coop has answered 401 to a token that worked again later the same
# day; the wait spares the owner a login then, and is short so a dead token is not sent for long.
UNAUTHORIZED_GRACE = 3 * 3600

# The `expires_at` of tokens whose refresh token came from an answer the client could not read.
_KEPT = 0.0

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
        self._ended = False
        # When Coop first answered 401 to the access token, with no accepted call since.
        self._unauthorized_since: float | None = None

    def __repr__(self) -> str:
        return f"CoopSession(expires_at={self._tokens.expires_at!r}, ended={self._ended!r})"

    @property
    def tokens(self) -> Tokens:
        """The tokens the session holds now."""
        return self._tokens

    async def access_token(self) -> str:
        """A valid access token, refreshed first if it has expired or a refresh is due."""
        async with self._lock:
            self._check_not_ended()
            now = self._clock()
            if now >= self._tokens.expires_at:
                return await self._refresh()
            if now >= self._tokens.refresh_at and not self._tokens.refresh_refused:
                return await self._refresh_early()
            return self._tokens.access_token

    async def refresh_after_401(self, stale_token: str) -> str:
        """After a call with `stale_token` answered 401: a new access token.

        Refreshes once, unless another caller already replaced that token; then its replacement
        is returned and nothing is sent. When the refresh is refused, now or before, it is a
        TemporaryFailure until the 401s have gone on for `UNAUTHORIZED_GRACE` or the access token
        has expired; then the session has ended.
        """
        async with self._lock:
            self._check_not_ended()
            if self._tokens.access_token != stale_token:
                return self._tokens.access_token
            try:
                return await self._refresh()
            except RefreshRefused:
                now = self._clock()
                if self._unauthorized_since is None:
                    self._unauthorized_since = now
                if (
                    now >= self._tokens.expires_at
                    or now - self._unauthorized_since >= UNAUTHORIZED_GRACE
                ):
                    self._ended = True
                    raise
                raise TemporaryFailure("Coop answered 401 and refused the refresh") from None

    def token_accepted(self) -> None:
        """A service took the access token, so an earlier 401 did not mean that it is dead."""
        self._unauthorized_since = None

    def _check_not_ended(self) -> None:
        if self._ended:
            raise RefreshRefused("Coop refused the refresh token; log in again")

    async def _refresh_early(self) -> str:
        """Refresh while the access token is still good, with the lock held. If Coop refuses or
        cannot answer, the access token stays in use."""
        old = self._tokens
        try:
            return await self._refresh()
        except RefreshRefused:
            _LOGGER.warning(
                "The Coop access token stays in use until it expires in %.0f hours; "
                "then the owner must log in again",
                (old.expires_at - self._clock()) / 3600,
            )
        except TemporaryFailure:
            if self._tokens is not old:
                # An unreadable answer gave a new refresh token, so the old tokens are spent.
                raise
            self._tokens = replace(old, refresh_at=self._clock() + REFRESH_AFTER)
            await self._store(self._tokens)
        return old.access_token

    async def _refresh(self) -> str:
        """Refresh, with the lock held, and hand the new tokens to `on_tokens` before returning.
        A refresh token that Coop has refused is not sent again."""
        old = self._tokens
        if old.refresh_refused:
            raise RefreshRefused("Coop refused the refresh token; log in again")
        _LOGGER.debug(
            "Refreshing the Coop session; the access token expires in %.0f seconds",
            old.expires_at - self._clock(),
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
            self._unauthorized_since = None
            await self._store(new)
            _LOGGER.info(
                "The Coop session was refreshed and the new tokens were stored; Coop gave %s",
                "no new refresh token"
                if new.refresh_token == old.refresh_token
                else "a new refresh token",
            )
            return new.access_token
        details = _error_details(answer)
        if status == 401 or (status == 400 and details.get("error") in _REFUSALS):
            _LOGGER.warning("Coop refused the refresh token: status %s, %r", status, details)
            self._tokens = replace(old, refresh_refused=True)
            await self._store(self._tokens)
            raise RefreshRefused("Coop refused the refresh token; log in again")
        _LOGGER.warning("The Coop refresh failed for now: status %s, %r", status, details)
        raise TemporaryFailure(f"the refresh answered {status}")

    async def _keep_rotated_refresh_token(self, old: Tokens, answer: object) -> None:
        """After a 200 the client could not read: keep a new refresh token if the answer has one.

        Coop may already have spent the old refresh token, so dropping a new one would end the
        session at the next refresh. The access token is marked expired, so the next call
        refreshes with the new refresh token, once: when that answer cannot be read either, the
        refresh counts as refused. Without that end, every call would refresh.
        """
        _LOGGER.warning(
            "The Coop refresh answered 200 with something the client cannot read: %r",
            _answer_shape(answer),
        )
        refresh = answer.get("refresh_token") if isinstance(answer, dict) else None
        again = old.expires_at == _KEPT
        if not isinstance(refresh, str) or not refresh:
            return
        if refresh == old.refresh_token and not again:
            return
        kept = replace(old, refresh_token=refresh, expires_at=_KEPT, refresh_refused=again)
        self._tokens = kept
        await self._store(kept)
        if again:
            _LOGGER.warning("The Coop refresh was unreadable twice in a row; the login has ended")
            raise RefreshRefused("Coop's refresh answers cannot be read; log in again")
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
