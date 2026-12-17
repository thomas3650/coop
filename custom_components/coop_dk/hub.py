"""The hub: the one Coop session, every call to Coop one at a time, and the parsed-receipt cache.

Nothing here calls Coop on its own: a call starts only when an operation is asked for, by an MCP
tool, an entity or the coordinator. The remote configuration is fetched by the first operation. The
shared list is never cached; every read calls Coop, and is told to the list listeners.
"""

from __future__ import annotations

import asyncio
import logging
from asyncio import sleep
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from time import monotonic

import aiohttp

from .coop_client import (
    CoopSession,
    Item,
    ParsedReceipt,
    ReceiptClient,
    ReceiptSummary,
    RefreshRefused,
    ShoppingListClient,
    Tokens,
    UnparsedReceipt,
    fetch_remote_configuration,
    parse_receipt,
)
from .coop_client.receipts import PAGE_PAUSE, ReceiptsSince

RECEIPT_CACHE_SIZE = 100

_LOGGER = logging.getLogger(__name__)

type ListListener = Callable[[list[Item]], None]


class HubError(Exception):
    """An operation the hub could not do. The message is fixed text, safe to hand to an agent."""


class LoginNeeded(HubError):
    """Coop refused the session's refresh token; the owner logs in again in Home Assistant."""

    def __init__(self) -> None:
        super().__init__(
            "The Coop login has expired. The owner must log in again in Home Assistant."
        )


class Refused(HubError):
    """The operation was refused before anything changed."""


@dataclass(frozen=True)
class _Clients:
    shopping: ShoppingListClient
    receipts: ReceiptClient


class Hub:
    """Every call to Coop goes through here, one at a time."""

    def __init__(
        self,
        http: aiohttp.ClientSession,
        config_url: str,
        tokens: Tokens,
        list_id: int,
        *,
        store_tokens: Callable[[Tokens], Awaitable[None]],
        on_login_needed: Callable[[], None],
        login_needed: bool = False,
    ) -> None:
        """`login_needed` starts the hub as a refused refresh leaves it: every operation raises
        `LoginNeeded` and nothing is sent to Coop, not even for the remote configuration."""
        self._http = http
        self._config_url = config_url
        self._tokens = tokens
        self._list_id = list_id
        self._store_tokens = store_tokens
        self._on_login_needed = on_login_needed
        self._lock = asyncio.Lock()
        self._clients: _Clients | None = None
        self._login_needed = login_needed
        self._last_items: list[Item] | None = None
        self._summaries: dict[str, ReceiptSummary] = {}
        self._receipts: OrderedDict[str, ParsedReceipt] = OrderedDict()
        self._last_unparsed: UnparsedReceipt | None = None
        # When the last walk ended, on the monotonic clock; None before the first walk.
        self._walk_ended: float | None = None
        self._list_listeners: list[ListListener] = []

    def __repr__(self) -> str:
        return f"Hub(list_id={self._list_id!r}, login_needed={self._login_needed!r})"

    @property
    def login_needed(self) -> bool:
        return self._login_needed

    def add_list_listener(self, listener: ListListener) -> Callable[[], None]:
        """Tell `listener` the items each time the list is read; returns the call that stops it."""
        self._list_listeners.append(listener)
        return lambda: self._list_listeners.remove(listener)

    async def _connect(self) -> _Clients:
        """The clients, fetching the remote configuration the first time. Called with the lock."""
        if self._clients is None:
            config = await fetch_remote_configuration(self._http, self._config_url)
            session = CoopSession(self._http, config, self._tokens, self._store_tokens)
            self._clients = _Clients(
                ShoppingListClient(self._http, config, session),
                ReceiptClient(self._http, config, session),
            )
        return self._clients

    async def _run[T](self, operation: Callable[[_Clients], Awaitable[T]]) -> T:
        async with self._lock:
            if self._login_needed:
                raise LoginNeeded
            try:
                return await operation(await self._connect())
            except RefreshRefused:
                # From here on nothing is sent to Coop until the owner has logged in again.
                # `on_login_needed` keeps that across restarts and reloads too; the re-login
                # reloads the integration with a new hub.
                self._login_needed = True
                self._on_login_needed()
                raise LoginNeeded from None

    async def _read(self, clients: _Clients) -> list[Item]:
        items = await clients.shopping.get_items(self._list_id)
        self._last_items = items
        for listener in list(self._list_listeners):
            try:
                listener(items)
            except Exception:
                # A listener's fault must not fail the operation that read the list.
                _LOGGER.exception("A list listener failed")
        return items

    # The shared list.

    async def get_list(self) -> list[Item]:
        """The list's items, open and shopped, read from Coop."""
        return await self._run(self._read)

    async def add_items(self, names: Sequence[str]) -> tuple[list[Item], list[Item]]:
        """Add the names in one bulk add, then read the list: the added items and the list."""

        async def operation(clients: _Clients) -> tuple[list[Item], list[Item]]:
            added = await clients.shopping.add_items(self._list_id, names)
            return added, await self._read(clients)

        return await self._run(operation)

    async def mark_as_shopped(self, item_id: int) -> list[Item]:
        """Move an open item to Indkøbte varer, then read the list."""
        return await self._change(item_id, shopped=False)

    async def put_back(self, item_id: int) -> list[Item]:
        """Put an item in Indkøbte varer back on the list, then read the list."""
        return await self._change(item_id, shopped=True)

    async def _change(self, item_id: int, *, shopped: bool) -> list[Item]:
        def present(items: list[Item] | None) -> bool:
            return items is not None and any(
                i.id == item_id and i.shopped == shopped for i in items
            )

        async def operation(clients: _Clients) -> list[Item]:
            if not present(self._last_items) and not present(await self._read(clients)):
                where = "in Indkøbte varer" if shopped else "open on the list"
                raise Refused(f"No item with id {item_id} is {where}. Nothing was changed.")
            if shopped:
                await clients.shopping.put_back(self._list_id, item_id)
            else:
                await clients.shopping.mark_as_shopped(self._list_id, item_id)
            return await self._read(clients)

        return await self._run(operation)

    # The receipts.

    def _keep_summaries(self, summaries: Sequence[ReceiptSummary]) -> None:
        # Kept, never replaced: an id a walk found stays known after a later read of the first page.
        self._summaries.update((s.receipt_id, s) for s in summaries)

    async def _list_receipts(self, clients: _Clients) -> list[ReceiptSummary]:
        summaries = await clients.receipts.list_receipts()
        self._keep_summaries(summaries)
        return summaries

    async def list_receipts(self) -> list[ReceiptSummary]:
        """The latest 25 receipts, read from Coop."""
        return await self._run(self._list_receipts)

    async def list_receipts_since(self, since: datetime) -> ReceiptsSince:
        """The receipts bought at or after `since`, newest first, walking back through the list
        page by page with the lock held for the whole walk; no receipt's own page is read. Its
        pages are `PAGE_PAUSE` apart, and its first page is at least that long after the last
        page of the walk before it, even one that failed."""

        async def operation(clients: _Clients) -> ReceiptsSince:
            # A walk that follows another waits out the rest of the pause first, so walks asked
            # for back to back read no faster than one long walk would.
            if self._walk_ended is not None:
                wait = PAGE_PAUSE - (monotonic() - self._walk_ended)
                if wait > 0:
                    await sleep(wait)
            try:
                found = await clients.receipts.list_receipts_since(since, pause=PAGE_PAUSE)
            finally:
                self._walk_ended = monotonic()
            self._keep_summaries(found.receipts)
            return found

        return await self._run(operation)

    async def _receipt(self, clients: _Clients, receipt_id: str) -> ParsedReceipt | UnparsedReceipt:
        """One receipt, from the cache or read and parsed. Called with the lock held, so parallel
        asks for one receipt fetch it once."""
        cached = self._receipts.get(receipt_id)
        if cached is not None:
            self._receipts.move_to_end(receipt_id)
            return cached
        summary = self._summaries.get(receipt_id)
        if summary is None:
            await self._list_receipts(clients)
            summary = self._summaries.get(receipt_id)
        if summary is None:
            raise Refused(f"No receipt with id {receipt_id} is among the latest receipts.")
        result = parse_receipt(await clients.receipts.get_receipt_page(receipt_id), summary)
        if isinstance(result, ParsedReceipt):
            # An unparsed receipt is not kept, so a later parser can try it again.
            self._receipts[receipt_id] = result
            while len(self._receipts) > RECEIPT_CACHE_SIZE:
                self._receipts.popitem(last=False)
        return result

    async def get_receipt(self, receipt_id: str) -> ParsedReceipt | UnparsedReceipt:
        """One receipt: from the cache if it was parsed before, else read and parsed.

        Its summary comes from the receipts read so far; an id not among them reads the list once
        more.
        """
        return await self._run(lambda clients: self._receipt(clients, receipt_id))

    async def last_receipt(self) -> ParsedReceipt | UnparsedReceipt | None:
        """The newest receipt, after one read of the first list page; None when there is none.

        Its own page is read only when this hub has not read it before: a parsed receipt comes
        from the cache, and the last unparsed one is remembered here, so a read on a schedule does
        not fetch it again. Both live in memory, so a new hub reads it once more.
        """

        async def operation(clients: _Clients) -> ParsedReceipt | UnparsedReceipt | None:
            summaries = await self._list_receipts(clients)
            if not summaries:
                return None
            newest = summaries[0].receipt_id
            if self._last_unparsed is not None and self._last_unparsed.receipt_id == newest:
                return self._last_unparsed
            result = await self._receipt(clients, newest)
            self._last_unparsed = result if isinstance(result, UnparsedReceipt) else None
            return result

        return await self._run(operation)
