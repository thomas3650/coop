"""The shared list's calls: the lists, their items, adding, marking as shopped, putting back.

This client has no call that removes an item or clears Indkøbte varer, by design: it has no code
path to Coop's call for that.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import aiohttp

from coop_client import _api, _http
from coop_client.config import RemoteConfiguration
from coop_client.errors import TemporaryFailure
from coop_client.session import CoopSession

OPEN = "Normal"
SHOPPED = "Completed"


@dataclass(frozen=True)
class ShoppingList:
    """One of the account's shopping lists."""

    id: int
    name: str
    permission: str
    share_type: str
    items_count: int | None


@dataclass(frozen=True)
class Item:
    """One item on a list. `state` is `Normal` (open) or `Completed` (Indkøbte varer)."""

    id: int
    name: str
    amount: int | float
    state: str
    category_name: str | None

    @property
    def shopped(self) -> bool:
        return self.state == SHOPPED


def _unrecognised() -> TemporaryFailure:
    return TemporaryFailure("Coop answered something the client does not recognise")


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _unrecognised()
    return value


def _str(value: Any) -> str:
    if not isinstance(value, str):
        raise _unrecognised()
    return value


def _list_from(node: Any) -> ShoppingList:
    if not isinstance(node, dict):
        raise _unrecognised()
    count = node.get("itemsCount")
    return ShoppingList(
        id=_int(node.get("id")),
        name=_str(node.get("name")),
        permission=_str(node.get("permission")),
        share_type=_str(node.get("shareType")),
        items_count=None if count is None else _int(count),
    )


def _item_from(node: Any) -> Item:
    if not isinstance(node, dict):
        raise _unrecognised()
    amount = node.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int | float):
        raise _unrecognised()
    category = node.get("categoryName")
    return Item(
        id=_int(node.get("id")),
        name=_str(node.get("name")),
        amount=amount,
        state=_str(node.get("state")),
        category_name=None if category is None else _str(category),
    )


def _array(body: bytes) -> list[Any]:
    data = _http.parse_json(body)
    if not isinstance(data, list):
        raise _unrecognised()
    return data


def _checked_id(value: int) -> int:
    # Ids go into the path, so only a positive integer gets there.
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("a list or item id is a positive integer")
    return value


class ShoppingListClient:
    """The shared list's calls, each with the session's token."""

    def __init__(
        self, http: aiohttp.ClientSession, config: RemoteConfiguration, session: CoopSession
    ) -> None:
        self._http = http
        self._base = config.shopping_list_base_url
        self._session = session

    def _url(self, *parts: str | int) -> str:
        return self._base + "/".join(str(p) for p in ("v1", "shopping-lists", *parts))

    async def list_shopping_lists(self) -> list[ShoppingList]:
        """The account's shopping lists."""
        body = await _api.send(self._http, self._session, "GET", self._url())
        return [_list_from(node) for node in _array(body)]

    async def get_items(self, list_id: int) -> list[Item]:
        """A list's items, open and shopped together."""
        url = self._url(_checked_id(list_id), "items")
        body = await _api.send(self._http, self._session, "GET", url)
        return [_item_from(node) for node in _array(body)]

    async def add_items(self, list_id: int, names: Sequence[str]) -> list[Item]:
        """Add free-text items, quantity 1, in one bulk add; the new items."""
        if not names or any(not isinstance(n, str) or not n.strip() for n in names):
            raise ValueError("every item needs a name, and there must be at least one")
        url = self._url(_checked_id(list_id), "items", "bulk")
        # Name and amount only: the app's model lets a free-text item carry no category or
        # suggestion.
        payload = [{"name": name, "amount": 1} for name in names]
        body = await _api.send(self._http, self._session, "POST", url, json_body=payload)
        return [_item_from(node) for node in _array(body)]

    async def mark_as_shopped(self, list_id: int, item_id: int) -> Item:
        """Move an item to Indkøbte varer."""
        url = self._url(_checked_id(list_id), "items", _checked_id(item_id), "complete")
        return _item_from(_http.parse_json(await _api.send(self._http, self._session, "PUT", url)))

    async def put_back(self, list_id: int, item_id: int) -> Item:
        """Put an item back on the list from Indkøbte varer.

        The app's put-back request was never captured. This sends it as the app's code describes:
        a PUT with no body, and without the app's `restoreItemOrder` query parameter, whose value
        is unknown.
        """
        url = self._url(_checked_id(list_id), "items", _checked_id(item_id), "uncomplete")
        return _item_from(_http.parse_json(await _api.send(self._http, self._session, "PUT", url)))
