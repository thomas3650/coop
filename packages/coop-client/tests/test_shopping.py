"""The shared list's calls: list the lists, read the items, add, mark as shopped, put back.

There is no delete: no method, and no request the client can send to Coop's delete call.
"""

import inspect
import logging
import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
import pytest
from coop_client import _api, shopping
from coop_client.config import RemoteConfiguration
from coop_client.errors import NotFound, RefreshRefused, TemporaryFailure
from coop_client.session import CoopSession
from coop_client.shopping import Item, ShoppingList, ShoppingListClient
from coop_client.tokens import Tokens
from fake_coop import FakeCoop

pytest_plugins = ["client_fixtures"]

LIST = 1001
OPEN_ITEM = 2001
SHOPPED_ITEM = 2002
LISTS_PATH = "/shopping-list/mobile-app/v1/shopping-lists"


async def _nothing(tokens: Tokens) -> None:
    return None


@pytest.fixture
def session(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> CoopSession:
    access, refresh = fake.issue_tokens()
    tokens = Tokens(access_token=access, refresh_token=refresh, expires_at=2**40, refresh_at=2**40)
    return CoopSession(http, config, tokens, _nothing)


@pytest.fixture
def client(
    http: aiohttp.ClientSession, config: RemoteConfiguration, session: CoopSession
) -> ShoppingListClient:
    return ShoppingListClient(http, config, session)


async def test_lists_the_lists(client: ShoppingListClient, fake: FakeCoop) -> None:
    lists = await client.list_shopping_lists()
    assert lists == [
        ShoppingList(
            id=LIST, name="Testlisten", permission="Owner", share_type="Shared", items_count=1
        )
    ]
    (sent,) = fake.requests
    assert (sent.method, sent.path) == ("GET", LISTS_PATH)


async def test_every_call_carries_the_app_s_headers(
    client: ShoppingListClient, session: CoopSession, fake: FakeCoop
) -> None:
    await client.list_shopping_lists()
    await client.get_items(LIST)
    await client.add_items(LIST, ["Testost"])
    await client.mark_as_shopped(LIST, OPEN_ITEM)
    await client.put_back(LIST, OPEN_ITEM)
    assert len(fake.requests) == 5
    for sent in fake.requests:
        assert sent.headers["Authorization"] == f"Bearer {session.tokens.access_token}"
        assert sent.headers["Accept-Language"] == "da-DK"
        assert sent.headers["User-Agent"].startswith("Dalvik/")
        assert "X-ActionName" not in sent.headers


async def test_reads_open_and_shopped_items(client: ShoppingListClient, fake: FakeCoop) -> None:
    items = await client.get_items(LIST)
    assert [(i.id, i.name, i.amount, i.state, i.shopped) for i in items] == [
        (OPEN_ITEM, "Testmælk", 1, "Normal", False),
        (SHOPPED_ITEM, "Opdigtet brød", 1, "Completed", True),
    ]
    assert fake.requests[0].path == f"{LISTS_PATH}/{LIST}/items"


async def test_several_names_are_one_bulk_add(client: ShoppingListClient, fake: FakeCoop) -> None:
    added = await client.add_items(LIST, ["Testost", "Opdigtede æg", "Testsaft"])
    (sent,) = fake.requests
    assert (sent.method, sent.path) == ("POST", f"{LISTS_PATH}/{LIST}/items/bulk")
    assert sent.body == [
        {"name": "Testost", "amount": 1},
        {"name": "Opdigtede æg", "amount": 1},
        {"name": "Testsaft", "amount": 1},
    ]
    assert [i.name for i in added] == ["Testost", "Opdigtede æg", "Testsaft"]
    assert all(isinstance(i, Item) and not i.shopped for i in added)
    names = {i.name for i in fake.lists[LIST].items.values()}
    assert {"Testost", "Opdigtede æg", "Testsaft"} <= names


@pytest.mark.parametrize("names", [[], [""], ["Testost", "   "]], ids=["none", "empty", "blank"])
async def test_nothing_to_add_sends_nothing(
    client: ShoppingListClient, fake: FakeCoop, names: list[str]
) -> None:
    with pytest.raises(ValueError, match="name"):
        await client.add_items(LIST, names)
    assert fake.requests == []


async def test_mark_as_shopped(client: ShoppingListClient, fake: FakeCoop) -> None:
    item = await client.mark_as_shopped(LIST, OPEN_ITEM)
    assert (item.id, item.state, item.shopped) == (OPEN_ITEM, "Completed", True)
    (sent,) = fake.requests
    assert (sent.method, sent.path) == ("PUT", f"{LISTS_PATH}/{LIST}/items/{OPEN_ITEM}/complete")
    assert sent.body is None
    assert sent.query == {}


async def test_put_back(client: ShoppingListClient, fake: FakeCoop) -> None:
    item = await client.put_back(LIST, SHOPPED_ITEM)
    assert (item.id, item.state, item.shopped) == (SHOPPED_ITEM, "Normal", False)
    (sent,) = fake.requests
    path = f"{LISTS_PATH}/{LIST}/items/{SHOPPED_ITEM}/uncomplete"
    assert (sent.method, sent.path) == ("PUT", path)
    assert sent.body is None
    assert sent.query == {}


@pytest.mark.parametrize("bad", [0, -1, True])
async def test_an_id_that_cannot_be_one_sends_nothing(
    client: ShoppingListClient, fake: FakeCoop, bad: int
) -> None:
    with pytest.raises(ValueError, match="id"):
        await client.get_items(bad)
    with pytest.raises(ValueError, match="id"):
        await client.mark_as_shopped(LIST, bad)
    with pytest.raises(ValueError, match="id"):
        await client.put_back(bad, OPEN_ITEM)
    assert fake.requests == []


async def test_a_401_refreshes_and_retries_once(
    client: ShoppingListClient, session: CoopSession, fake: FakeCoop
) -> None:
    stale = session.tokens.access_token
    fake.revoke_access_tokens()
    items = await client.get_items(LIST)
    assert len(items) == 2
    assert [(r.method, r.path) for r in fake.requests] == [
        ("GET", f"{LISTS_PATH}/{LIST}/items"),
        ("POST", "/oauth2/token"),
        ("GET", f"{LISTS_PATH}/{LIST}/items"),
    ]
    assert fake.requests[0].headers["Authorization"] == f"Bearer {stale}"
    assert fake.requests[2].headers["Authorization"] == f"Bearer {session.tokens.access_token}"


async def test_a_second_401_is_temporary_and_not_retried_again(
    client: ShoppingListClient, fake: FakeCoop
) -> None:
    fake.reject_bearer = True
    with pytest.raises(TemporaryFailure):
        await client.add_items(LIST, ["Testost"])
    assert [(r.method, r.path) for r in fake.requests] == [
        ("POST", f"{LISTS_PATH}/{LIST}/items/bulk"),
        ("POST", "/oauth2/token"),
        ("POST", f"{LISTS_PATH}/{LIST}/items/bulk"),
    ]


async def test_a_401_is_logged_naming_the_service_only(
    client: ShoppingListClient,
    session: CoopSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    stale = session.tokens.access_token
    fake.revoke_access_tokens()
    with caplog.at_level(logging.WARNING, logger="coop_client"):
        await client.get_items(LIST)
    service = urlsplit(config.shopping_list_base_url).hostname
    assert f"Coop's {service} answered 401;" in caplog.text
    assert str(LIST) not in caplog.text
    assert stale not in caplog.text


async def test_a_refused_refresh_after_a_401_reaches_the_caller_once_the_grace_is_over(
    client: ShoppingListClient, fake: FakeCoop, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.revoke_access_tokens()
    fake.refresh_error = "invalid_grant"
    with pytest.raises(TemporaryFailure):
        await client.list_shopping_lists()
    assert len(fake.requests) == 2
    monkeypatch.setattr("coop_client.session.UNAUTHORIZED_GRACE", 0)
    with pytest.raises(RefreshRefused):
        await client.list_shopping_lists()
    # The refused refresh token was not sent a second time.
    assert len(fake.sent("POST", "/oauth2/token")) == 1


async def test_an_accepted_call_starts_the_grace_over(
    client: ShoppingListClient, fake: FakeCoop, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.refresh_error = "invalid_grant"
    fake.reject_bearer = True
    with pytest.raises(TemporaryFailure):
        await client.list_shopping_lists()
    fake.reject_bearer = False
    await client.list_shopping_lists()
    fake.reject_bearer = True
    # Counted from the first 401 the grace would be over; counted from this one it is not.
    monkeypatch.setattr("coop_client.session.UNAUTHORIZED_GRACE", 0.0001)
    with pytest.raises(TemporaryFailure):
        await client.list_shopping_lists()


async def test_a_missing_list_or_item_is_not_found(client: ShoppingListClient) -> None:
    with pytest.raises(NotFound):
        await client.get_items(9999)
    with pytest.raises(NotFound):
        await client.mark_as_shopped(LIST, 9999)
    with pytest.raises(NotFound):
        await client.put_back(LIST, 9999)


@pytest.mark.parametrize("status", [500, 502, 503, 429, 400, 403])
async def test_other_answers_are_temporary(
    client: ShoppingListClient, fake: FakeCoop, status: int
) -> None:
    fake.fail_with = status
    fake.fail_body = []
    with pytest.raises(TemporaryFailure):
        await client.list_shopping_lists()
    assert len(fake.requests) == 1


async def test_an_unrecognised_body_is_temporary(
    client: ShoppingListClient, fake: FakeCoop
) -> None:
    fake.lists[LIST].items[OPEN_ITEM].name = None  # type: ignore[assignment]
    with pytest.raises(TemporaryFailure):
        await client.get_items(LIST)


# No delete.


def test_the_client_has_no_method_that_deletes() -> None:
    public = [n for n in dir(ShoppingListClient) if not n.startswith("_")]
    assert public == [
        "add_items",
        "get_items",
        "list_shopping_lists",
        "mark_as_shopped",
        "put_back",
    ]
    assert not [
        n for n in dir(ShoppingListClient) if re.search(r"delete|remove|clear", n, re.IGNORECASE)
    ]


def test_the_module_never_names_the_delete_method() -> None:
    source = Path(inspect.getfile(shopping)).read_text(encoding="utf-8")
    assert not re.search(r"delete", source, re.IGNORECASE)


async def test_a_whole_round_sends_no_delete(client: ShoppingListClient, fake: FakeCoop) -> None:
    await client.list_shopping_lists()
    (added,) = await client.add_items(LIST, ["Testost"])
    await client.mark_as_shopped(LIST, added.id)
    await client.put_back(LIST, added.id)
    await client.get_items(LIST)
    assert {r.method for r in fake.requests} == {"GET", "POST", "PUT"}
    assert fake.sent("DELETE") == []


@pytest.mark.parametrize("method", ["DELETE", "PATCH", "delete"])
async def test_the_client_refuses_to_send_any_other_method(
    http: aiohttp.ClientSession,
    session: CoopSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    method: str,
) -> None:
    url = f"{config.shopping_list_base_url}v1/shopping-lists/{LIST}/items/{OPEN_ITEM}"
    # With an expired token, so a refusal that came after the refresh would show in the log too.
    expired = CoopSession(http, config, replace(session.tokens, expires_at=0), _nothing)
    with pytest.raises(ValueError, match="GET, POST and PUT"):
        await _api.send(http, expired, method, url)
    assert fake.requests == []
    assert OPEN_ITEM in fake.lists[LIST].items


def test_no_module_of_the_client_names_the_delete_method() -> None:
    package = Path(inspect.getfile(shopping)).parent
    for module in package.glob("*.py"):
        source = module.read_text(encoding="utf-8")
        assert not re.search(r"\.delete\(|[\"']DELETE[\"']", source), module.name
