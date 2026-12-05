"""The owner's receipts: the latest 25, and one receipt's page.

Only the first page of the list is read. How the app asks for the page after `nextCursor` was
never captured, so no cursor is ever sent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from coop_client import _api
from coop_client.config import RemoteConfiguration
from coop_client.errors import TemporaryFailure
from coop_client.session import CoopSession

LIST_LIMIT = "25"
MAX_PAGE_BYTES = 1_000_000
RECEIPT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
COPENHAGEN = ZoneInfo("Europe/Copenhagen")


@dataclass(frozen=True)
class ReceiptSummary:
    """One receipt as the list gives it. `total_ore` is the total in whole øre."""

    receipt_id: str
    purchased_at: datetime
    store_name: str
    total_ore: int
    currency: str


def is_receipt_id(value: str) -> bool:
    """True if `value` has the shape of a receipt id: 1–64 letters, digits, `-` or `_`."""
    return isinstance(value, str) and RECEIPT_ID.fullmatch(value) is not None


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
        """The latest 25 receipts, newest first."""
        body = await _api.send(
            self._http, self._session, "GET", self._base + "list", params={"limit": LIST_LIMIT}
        )
        try:
            data = json.loads(body, parse_float=Decimal)
        except ValueError:
            raise _unrecognised() from None
        receipts = data.get("receipts") if isinstance(data, dict) else None
        if not isinstance(receipts, list):
            raise _unrecognised()
        return [_summary(node) for node in receipts]

    async def get_receipt_page(self, receipt_id: str) -> str:
        """One receipt's HTML page. The id is checked before it goes into the path; a page over
        1 MB is refused."""
        if not is_receipt_id(receipt_id):
            raise ValueError("a receipt id is 1-64 letters, digits, '-' or '_'")
        body = await _api.send(
            self._http, self._session, "GET", self._base + receipt_id, limit=MAX_PAGE_BYTES
        )
        return body.decode("utf-8", errors="replace")
