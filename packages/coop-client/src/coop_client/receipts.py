"""The owner's receipts: the list, page by page, and one receipt's page.

The list comes 25 at a time. The app asks for the next page by sending the previous answer's
`nextCursor` back as `cursor`, and stops when there is none: read in the app's code (app 26.12.0),
and measured on 2026-12-06 with four pages in a row.
"""

from __future__ import annotations

import json
import re
from asyncio import sleep
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from . import _api
from .config import RemoteConfiguration
from .errors import TemporaryFailure
from .session import CoopSession

LIST_LIMIT = "25"
MAX_PAGE_BYTES = 1_000_000
RECEIPT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# The one captured cursor was 13 such characters; the bound leaves room without taking anything.
CURSOR = re.compile(r"[A-Za-z0-9+/=_.:-]{1,512}")
# A walk back through the list stops here even if it has not reached its date: 250 receipts.
MAX_PAGES = 10
# Seconds between two pages of one walk, so it never reads faster than a person scrolling.
PAGE_PAUSE = 2.0
COPENHAGEN = ZoneInfo("Europe/Copenhagen")


@dataclass(frozen=True)
class ReceiptSummary:
    """One receipt as the list gives it. `total_ore` is the total in whole øre."""

    receipt_id: str
    purchased_at: datetime
    store_name: str
    total_ore: int
    currency: str


@dataclass(frozen=True)
class ReceiptPage:
    """One page of the list, newest first; `next_cursor` is None on the last page."""

    receipts: list[ReceiptSummary]
    next_cursor: str | None


@dataclass(frozen=True)
class ReceiptsSince:
    """The receipts from a date on, newest first. `complete` is False when the walk stopped at
    `MAX_PAGES` before it reached the date, so older receipts may be missing."""

    receipts: list[ReceiptSummary]
    complete: bool


def is_receipt_id(value: str) -> bool:
    """True if `value` has the shape of a receipt id: 1–64 letters, digits, `-` or `_`."""
    return isinstance(value, str) and RECEIPT_ID.fullmatch(value) is not None


def is_cursor(value: Any) -> bool:
    """True if `value` has the shape of a list cursor."""
    return isinstance(value, str) and CURSOR.fullmatch(value) is not None


def _unrecognised() -> TemporaryFailure:
    return TemporaryFailure("Coop's receipt list holds something the client does not recognise")


def purchase_time(text: Any) -> datetime:
    """The purchase time, read as Copenhagen local time.

    The field ends in `Z`, but one receipt's own face showed the same clock time, so the `Z` is
    not taken to mean UTC.
    """
    if not isinstance(text, str):
        raise _unrecognised()
    try:
        moment = datetime.fromisoformat(text.removesuffix("Z"))
    except ValueError:
        raise _unrecognised() from None
    if moment.tzinfo is not None:
        raise _unrecognised()
    return moment.replace(tzinfo=COPENHAGEN)


def kroner_to_ore(value: Any) -> int:
    """A JSON amount in kroner, as whole øre; an amount with a fraction of an øre is refused."""
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise _unrecognised()
    try:
        ore = Decimal(value) * 100
    except InvalidOperation:
        raise _unrecognised() from None
    if ore != ore.to_integral_value():
        raise _unrecognised()
    return int(ore)


def _summary(node: Any) -> ReceiptSummary:
    if not isinstance(node, dict):
        raise _unrecognised()
    receipt_id, store, total = node.get("receiptId"), node.get("storeName"), node.get("totalAmount")
    if not isinstance(receipt_id, str) or not isinstance(store, str) or not isinstance(total, dict):
        raise _unrecognised()
    currency = total.get("currency")
    if not isinstance(currency, str):
        raise _unrecognised()
    return ReceiptSummary(
        receipt_id=receipt_id,
        purchased_at=purchase_time(node.get("localPurchaseTimestamp")),
        store_name=store,
        total_ore=kroner_to_ore(total.get("value")),
        currency=currency,
    )


class ReceiptClient:
    """The receipt calls, with the session's token."""

    def __init__(
        self, http: aiohttp.ClientSession, config: RemoteConfiguration, session: CoopSession
    ) -> None:
        self._http = http
        self._base = config.receipts_base_url + "v1/receipt/"
        self._session = session

    async def list_receipts(self) -> list[ReceiptSummary]:
        """The latest 25 receipts, newest first. The answer's `nextCursor` is not read, so a
        cursor of a shape not yet seen never stops the first page."""
        receipts, _ = await self._read_page(None)
        return receipts

    async def list_receipt_page(self, cursor: str | None = None) -> ReceiptPage:
        """One page of the list: the first without a cursor, the next with the cursor the page
        before it gave. A cursor of another shape sends nothing; an answer whose `nextCursor`
        has another shape is unrecognised, since it would be sent back out."""
        if cursor is not None and not is_cursor(cursor):
            raise ValueError("a cursor is the nextCursor of the page before")
        receipts, next_cursor = await self._read_page(cursor)
        # The app ends its walk on a missing or null cursor.
        if next_cursor is not None and not is_cursor(next_cursor):
            raise _unrecognised()
        return ReceiptPage(receipts, next_cursor)

    async def list_receipts_since(
        self, since: datetime, *, max_pages: int = MAX_PAGES, pause: float = PAGE_PAUSE
    ) -> ReceiptsSince:
        """The receipts bought at or after `since`, newest first, page by page, with `pause`
        seconds between pages. Only list pages are read, never a receipt's own page. `since`
        must carry its time zone."""
        if since.tzinfo is None:
            raise ValueError("since must carry its time zone")
        found: list[ReceiptSummary] = []
        cursor: str | None = None
        for number in range(max_pages):
            if number:
                await sleep(pause)
            page = await self.list_receipt_page(cursor)
            found.extend(r for r in page.receipts if r.purchased_at >= since)
            reached = not page.receipts or min(r.purchased_at for r in page.receipts) < since
            if reached or page.next_cursor is None:
                return ReceiptsSince(found, complete=True)
            cursor = page.next_cursor
        return ReceiptsSince(found, complete=False)

    async def _read_page(self, cursor: str | None) -> tuple[list[ReceiptSummary], Any]:
        params = {"limit": LIST_LIMIT}
        if cursor is not None:
            params["cursor"] = cursor
        body = await _api.send(self._http, self._session, "GET", self._base + "list", params=params)
        try:
            data = json.loads(body, parse_float=Decimal)
        except ValueError:
            raise _unrecognised() from None
        receipts = data.get("receipts") if isinstance(data, dict) else None
        if not isinstance(receipts, list):
            raise _unrecognised()
        return [_summary(node) for node in receipts], data.get("nextCursor")

    async def get_receipt_page(self, receipt_id: str) -> str:
        """One receipt's HTML page. The id is checked before it goes into the path; a page over
        1 MB is refused."""
        if not is_receipt_id(receipt_id):
            raise ValueError("a receipt id is 1-64 letters, digits, '-' or '_'")
        body = await _api.send(
            self._http, self._session, "GET", self._base + receipt_id, limit=MAX_PAGE_BYTES
        )
        return body.decode("utf-8", errors="replace")
