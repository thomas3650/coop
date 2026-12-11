"""The MCP tools: their schemas, the check of every input at the edge, and their answers.

Every tool goes through the hub. There is no tool that deletes an item, clears Indkøbte varer or
renames an item.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time
from typing import Any

from .coop_client import (
    CoopError,
    Item,
    NotFound,
    ParsedReceipt,
    ReceiptSummary,
    TemporaryFailure,
    UnparsedReceipt,
    is_receipt_id,
)
from .coop_client.receipts import COPENHAGEN, LIST_LIMIT, MAX_PAGES, PAGE_PAUSE
from .hub import Hub, HubError

_LOGGER = logging.getLogger(__name__)

MAX_NAMES = 50
MAX_NAME_LENGTH = 100
MAX_ITEM_ID = 2**63 - 1
# The most receipts one walk back to a date gives: its page cap times the receipts on a page.
MAX_WALK_RECEIPTS = MAX_PAGES * int(LIST_LIMIT)
# ASCII digits only: `\d` would take other scripts' digits too.
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_ITEM_ID_SCHEMA = {"type": "integer", "minimum": 1, "maximum": MAX_ITEM_ID}
_NO_INPUT = {"type": "object", "properties": {}, "additionalProperties": False}
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True}
_WRITES = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_shared_list",
        "title": "Read the shared shopping list",
        "description": (
            "Read the family's shared Coop shopping list: the open items, and the items in "
            "Indkøbte varer (shopped). Each item has an id, a name and an amount."
        ),
        "inputSchema": _NO_INPUT,
        "annotations": _READ_ONLY,
    },
    {
        "name": "add_item",
        "title": "Add items to the shared shopping list",
        "description": (
            "Add one or more free-text items, each with amount 1, to the shared shopping list "
            "in one call. Pass every item to add at once. Returns the added items and the list."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "names": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": MAX_NAMES,
                    "items": {"type": "string", "minLength": 1, "maxLength": MAX_NAME_LENGTH},
                    "description": "The items' names; each 1-100 characters after trimming.",
                }
            },
            "required": ["names"],
            "additionalProperties": False,
        },
        "annotations": {**_WRITES, "idempotentHint": False},
    },
    {
        "name": "mark_as_shopped",
        "title": "Mark an item as shopped",
        "description": (
            "Move an open item to Indkøbte varer. `item_id` is an open item's id from "
            "get_shared_list. Returns the list."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": _ITEM_ID_SCHEMA},
            "required": ["item_id"],
            "additionalProperties": False,
        },
        "annotations": {**_WRITES, "idempotentHint": True},
    },
    {
        "name": "put_back",
        "title": "Put an item back on the list",
        "description": (
            "Move an item from Indkøbte varer back to the open items. `item_id` is the id of an "
            "item in Indkøbte varer, from get_shared_list. Returns the list."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": _ITEM_ID_SCHEMA},
            "required": ["item_id"],
            "additionalProperties": False,
        },
        "annotations": {**_WRITES, "idempotentHint": True},
    },
    {
        "name": "list_receipts",
        "title": "List the latest receipts",
        "description": (
            "The owner's latest 25 Coop receipts, newest first: each receipt's id, purchase "
            "time, store and total. With `since`, a date (YYYY-MM-DD), every receipt bought on "
            "or after that day in Copenhagen instead, read back page by page, "
            f"{PAGE_PAUSE:g} seconds apart; one call gives at most {MAX_WALK_RECEIPTS} receipts, "
            "and `complete` is false when it stopped there before reaching the day. Pick the "
            "latest date that answers the question: every page further back is one more read, "
            f"up to {MAX_PAGES} for an old date. Amounts are in øre (integer) and in kroner "
            "(text)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "since": {
                    "type": "string",
                    "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
                    "description": "A date, YYYY-MM-DD, not after today.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY,
    },
    {
        "name": "get_receipt",
        "title": "Read one receipt",
        "description": (
            "One receipt's lines, quantities, prices, discounts and totals. `receipt_id` comes "
            "from list_receipts. A small mismatch between the lines and the total (up to 1.00 kr) "
            "still returns the lines with a `warning`; a larger mismatch or unknown layout is "
            "answered as unparsed, with no lines. Amounts are in øre (integer) and in kroner "
            "(text)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "receipt_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"},
            },
            "required": ["receipt_id"],
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY,
    },
]

TOOL_NAMES = frozenset(tool["name"] for tool in TOOLS)


class UnknownTool(Exception):
    """No tool has the name asked for."""


class BadInput(Exception):
    """A tool's input does not match its schema. The message names the field, never its value."""


# The answers.


def result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    """A tool result: the payload as JSON text and as structured content."""
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def error(message: str) -> dict[str, Any]:
    return result({"error": message}, is_error=True)


def kroner(ore: int) -> str:
    """Whole øre as kroner text, with a point: -590 is `-5.90`."""
    sign = "-" if ore < 0 else ""
    whole, rest = divmod(abs(ore), 100)
    return f"{sign}{whole}.{rest:02d}"


def _amount(prefix: str, ore: int | None) -> dict[str, Any]:
    return {
        f"{prefix}_ore": ore,
        f"{prefix}_kroner": None if ore is None else kroner(ore),
    }


def _time(moment: datetime) -> str:
    return moment.isoformat()


def _item(item: Item) -> dict[str, Any]:
    return {"id": item.id, "name": item.name, "amount": item.amount}


def shared_list(items: list[Item]) -> dict[str, Any]:
    return {
        "open": [_item(i) for i in items if not i.shopped],
        "shopped": [_item(i) for i in items if i.shopped],
    }


def _summary(summary: ReceiptSummary) -> dict[str, Any]:
    return {
        "receipt_id": summary.receipt_id,
        "purchased_at": _time(summary.purchased_at),
        "store_name": summary.store_name,
        **_amount("total", summary.total_ore),
        "currency": summary.currency,
    }


def receipt(found: ParsedReceipt | UnparsedReceipt) -> dict[str, Any]:
    """A receipt's purchase details only: no member, transaction or receipt number, payment or
    address, none of which the parser keeps."""
    head = {
        "receipt_id": found.receipt_id,
        "purchased_at": _time(found.purchased_at),
        "store_name": found.store_name,
        **_amount("total", found.total_ore),
    }
    if isinstance(found, UnparsedReceipt):
        return {**head, "parsed": False, "reason": found.reason}
    payload: dict[str, Any] = {
        **head,
        "parsed": True,
        **_amount("vat", found.vat_ore),
        "total_rows": [
            {
                "label": row.label,
                **_amount("amount", row.amount_ore),
                "bonus_detail": row.bonus_detail,
            }
            for row in found.total_rows
        ],
        "lines": [
            {
                "text": line.text,
                "quantity": line.quantity,
                **_amount("unit_price", line.unit_price_ore),
                **_amount("line_total", line.line_total_ore),
                "discounts": [
                    {"label": d.label, **_amount("amount", d.amount_ore)} for d in line.discounts
                ],
            }
            for line in found.lines
        ],
    }
    if found.warning is not None:
        payload["warning"] = found.warning
    return payload


# The input checks.


def _fields(
    arguments: Any, required: frozenset[str], optional: frozenset[str] = frozenset()
) -> dict[str, Any]:
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise BadInput("the arguments must be an object")
    unknown = set(arguments) - required - optional
    if unknown:
        raise BadInput("unknown argument: " + ", ".join(sorted(str(k)[:40] for k in unknown)))
    missing = required - set(arguments)
    if missing:
        raise BadInput("missing argument: " + ", ".join(sorted(missing)))
    return arguments


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_NAMES:
        raise BadInput(f"names must be a list of 1-{MAX_NAMES} texts")
    names = []
    for name in value:
        if not isinstance(name, str):
            raise BadInput("every name must be a text")
        trimmed = name.strip()
        if not 1 <= len(trimmed) <= MAX_NAME_LENGTH:
            raise BadInput(f"every name must be 1-{MAX_NAME_LENGTH} characters after trimming")
        names.append(trimmed)
    return names


def _item_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_ITEM_ID:
        raise BadInput("item_id must be a positive integer")
    return value


def _receipt_id(value: Any) -> str:
    if not isinstance(value, str) or not is_receipt_id(value):
        raise BadInput("receipt_id must be 1-64 letters, digits, '-' or '_'")
    return value


def since_date(value: Any) -> datetime:
    """A date, `YYYY-MM-DD` and not after today in Copenhagen, as midnight in Copenhagen: purchase
    times are Copenhagen time."""
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        raise BadInput("since must be a date, YYYY-MM-DD")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise BadInput("since must be a date, YYYY-MM-DD") from None
    if day > datetime.now(COPENHAGEN).date():
        raise BadInput("since must not be after today")
    return datetime.combine(day, time(), tzinfo=COPENHAGEN)


# The calls.


async def _get_shared_list(hub: Hub, arguments: Any) -> dict[str, Any]:
    _fields(arguments, frozenset())
    return shared_list(await hub.get_list())


async def _add_item(hub: Hub, arguments: Any) -> dict[str, Any]:
    names = _names(_fields(arguments, frozenset({"names"}))["names"])
    added, items = await hub.add_items(names)
    return {"added": [_item(i) for i in added], **shared_list(items)}


async def _mark_as_shopped(hub: Hub, arguments: Any) -> dict[str, Any]:
    item_id = _item_id(_fields(arguments, frozenset({"item_id"}))["item_id"])
    return shared_list(await hub.mark_as_shopped(item_id))


async def _put_back(hub: Hub, arguments: Any) -> dict[str, Any]:
    item_id = _item_id(_fields(arguments, frozenset({"item_id"}))["item_id"])
    return shared_list(await hub.put_back(item_id))


async def list_receipts(hub: Hub, arguments: Any) -> dict[str, Any]:
    """The latest 25 receipts; with `since`, every receipt since that day and `complete`."""
    fields = _fields(arguments, frozenset(), frozenset({"since"}))
    if "since" not in fields:
        return {"receipts": [_summary(s) for s in await hub.list_receipts()]}
    found = await hub.list_receipts_since(since_date(fields["since"]))
    return {"receipts": [_summary(s) for s in found.receipts], "complete": found.complete}


async def get_receipt(hub: Hub, arguments: Any) -> dict[str, Any]:
    """One receipt with its lines, or unparsed with none."""
    receipt_id = _receipt_id(_fields(arguments, frozenset({"receipt_id"}))["receipt_id"])
    return receipt(await hub.get_receipt(receipt_id))


_CALLS: dict[str, Callable[[Hub, Any], Awaitable[dict[str, Any]]]] = {
    "get_shared_list": _get_shared_list,
    "add_item": _add_item,
    "mark_as_shopped": _mark_as_shopped,
    "put_back": _put_back,
    "list_receipts": list_receipts,
    "get_receipt": get_receipt,
}


async def call_tool(hub: Hub, name: str, arguments: Any) -> dict[str, Any]:
    """Run a tool and answer its result; a refused input or a failed call is a tool error."""
    call = _CALLS.get(name)
    if call is None:
        raise UnknownTool(name)
    try:
        return result(await call(hub, arguments))
    except BadInput as err:
        return error(f"Invalid input: {err}")
    except HubError as err:
        return error(str(err))
    except NotFound:
        return error("Coop no longer has that item or list.")
    except TemporaryFailure:
        return error(
            "Coop could not be reached or gave an answer that was not understood. Try again later."
        )
    except CoopError:
        return error("The call to Coop failed.")
    except Exception as err:  # noqa: BLE001 - an agent gets a tool error, never a stack trace
        _LOGGER.error("The tool %s failed: %s", name, type(err).__name__)
        return error("The tool failed unexpectedly.")
