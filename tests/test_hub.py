"""The hub: one call to Coop at a time, the id checks, a re-read after each write, the receipt
cache, and a refused refresh that stops every call until the owner logs in again."""

import asyncio
from unittest.mock import patch

import aiohttp
import pytest
from coop_helpers import InFlight, logged_in
from fake_coop import (
    LIST_PATH,
    RECEIPT_PATH,
    FakeCoop,
    FakeReceipt,
    FakeReceiptLine,
    build_receipt_page,
)

from custom_components.coop_dk import hub as hub_module
from custom_components.coop_dk.coop_client import ParsedReceipt, Tokens, UnparsedReceipt
from custom_components.coop_dk.hub import Hub, LoginNeeded, Refused

pytest_plugins = ["coop_fixtures"]

ITEMS = f"{LIST_PATH}/1001/items"


class Recorder:
    def __init__(self) -> None:
        self.stored: list[Tokens] = []
        self.login_needed = 0

    async def store(self, tokens: Tokens) -> None:
        self.stored.append(tokens)

    def needs_login(self) -> None:
        self.login_needed += 1


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


def make_hub(
    http: aiohttp.ClientSession,
    config_url: str,
    fake: FakeCoop,
    recorder: Recorder,
    tokens: Tokens | None = None,
) -> Hub:
    return Hub(
        http,
        config_url,
        tokens or logged_in(fake),
        1001,
        store_tokens=recorder.store,
        on_login_needed=recorder.needs_login,
    )


@pytest.fixture
def hub(http: aiohttp.ClientSession, config_url: str, fake: FakeCoop, recorder: Recorder) -> Hub:
    return make_hub(http, config_url, fake, recorder)


def calls(fake: FakeCoop) -> list[tuple[str, str]]:
    """What reached the fake, without the remote configuration."""
    return [(r.method, r.path) for r in fake.requests if not r.path.startswith("/appconfig")]


async def test_every_read_calls_coop(hub: Hub, fake: FakeCoop) -> None:
    first = await hub.get_list()
    second = await hub.get_list()
    assert {i.id for i in first} == {2001, 2002}
    assert first == second
    assert calls(fake) == [("GET", ITEMS), ("GET", ITEMS)]
    assert len(fake.sent("GET", "/appconfig")) == 1


async def test_add_items_is_one_bulk_add_then_a_read(hub: Hub, fake: FakeCoop) -> None:
    added, items = await hub.add_items(["Testost", "Opdigtet kaffe"])
    assert [i.name for i in added] == ["Testost", "Opdigtet kaffe"]
    assert {i.name for i in items} >= {"Testost", "Opdigtet kaffe", "Testmælk"}
    assert calls(fake) == [("POST", f"{ITEMS}/bulk"), ("GET", ITEMS)]


async def test_mark_as_shopped_a_known_item_changes_then_reads(hub: Hub, fake: FakeCoop) -> None:
    await hub.get_list()
    fake.requests.clear()
    items = await hub.mark_as_shopped(2001)
    assert next(i for i in items if i.id == 2001).shopped
    assert calls(fake) == [("PUT", f"{ITEMS}/2001/complete"), ("GET", ITEMS)]


async def test_an_item_not_in_the_last_read_is_read_once_more(hub: Hub, fake: FakeCoop) -> None:
    await hub.get_list()
    fake.lists[1001].items[2500] = type(fake.lists[1001].items[2001])(2500, "Testsukker")
    fake.requests.clear()
    await hub.mark_as_shopped(2500)
    assert calls(fake) == [
        ("GET", ITEMS),
        ("PUT", f"{ITEMS}/2500/complete"),
        ("GET", ITEMS),
    ]


async def test_an_absent_item_is_refused_without_a_change(hub: Hub, fake: FakeCoop) -> None:
    await hub.get_list()
    fake.requests.clear()
    with pytest.raises(Refused):
        await hub.mark_as_shopped(9999)
    assert calls(fake) == [("GET", ITEMS)]


async def test_an_item_in_the_wrong_state_is_refused(hub: Hub, fake: FakeCoop) -> None:
    with pytest.raises(Refused):
        await hub.mark_as_shopped(2002)
    with pytest.raises(Refused):
        await hub.put_back(2001)
    assert fake.sent("PUT") == []


async def test_put_back_moves_an_item_back(hub: Hub, fake: FakeCoop) -> None:
    items = await hub.put_back(2002)
    assert not next(i for i in items if i.id == 2002).shopped
    assert calls(fake) == [("GET", ITEMS), ("PUT", f"{ITEMS}/2002/uncomplete"), ("GET", ITEMS)]


async def test_calls_to_coop_are_made_one_at_a_time(
    hub: Hub, fake: FakeCoop, in_flight: InFlight
) -> None:
    in_flight.delay = 0.02
    await asyncio.gather(
        hub.get_list(),
        hub.add_items(["Testost"]),
        hub.list_receipts(),
        hub.get_list(),
        hub.mark_as_shopped(2001),
    )
    assert len(calls(fake)) >= 7
    assert in_flight.most == 1


async def test_a_parsed_receipt_is_read_once(hub: Hub, fake: FakeCoop) -> None:
    await hub.list_receipts()
    first = await hub.get_receipt("rcpt-0002")
    fake.requests.clear()
    second = await hub.get_receipt("rcpt-0002")
    assert isinstance(first, ParsedReceipt)
    assert second == first
    assert fake.requests == []


async def test_parallel_asks_for_one_receipt_fetch_it_once(
    hub: Hub, fake: FakeCoop, in_flight: InFlight
) -> None:
    await hub.list_receipts()
    in_flight.delay = 0.02
    # Both asks queue behind a call already running, then find the cache empty.
    _, first, second = await asyncio.gather(
        hub.get_list(), hub.get_receipt("rcpt-0002"), hub.get_receipt("rcpt-0002")
    )
    assert first == second
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0002")) == 1


async def test_a_receipt_not_listed_reads_the_list_once(hub: Hub, fake: FakeCoop) -> None:
    result = await hub.get_receipt("rcpt-0001")
    assert isinstance(result, ParsedReceipt)
    assert calls(fake) == [("GET", f"{RECEIPT_PATH}/list"), ("GET", f"{RECEIPT_PATH}/rcpt-0001")]


async def test_an_unknown_receipt_is_refused_after_one_list(hub: Hub, fake: FakeCoop) -> None:
    with pytest.raises(Refused):
        await hub.get_receipt("rcpt-9999")
    assert calls(fake) == [("GET", f"{RECEIPT_PATH}/list")]


async def test_an_unparsed_receipt_is_not_kept(hub: Hub, fake: FakeCoop) -> None:
    page = build_receipt_page([FakeReceiptLine("TESTÆBLER", "12,50")], total="99,00", vat="2,50")
    fake.receipts.insert(
        0, FakeReceipt("rcpt-bad", "2026-01-16T10:00:00Z", "Testbutik", 99.0, page)
    )
    first = await hub.get_receipt("rcpt-bad")
    second = await hub.get_receipt("rcpt-bad")
    assert isinstance(first, UnparsedReceipt)
    assert isinstance(second, UnparsedReceipt)
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-bad")) == 2


async def test_the_cache_keeps_only_the_most_recent(hub: Hub, fake: FakeCoop) -> None:
    with patch.object(hub_module, "RECEIPT_CACHE_SIZE", 1):
        await hub.get_receipt("rcpt-0002")
        await hub.get_receipt("rcpt-0001")
        await hub.get_receipt("rcpt-0001")
        await hub.get_receipt("rcpt-0002")
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0001")) == 1
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0002")) == 2


async def test_the_cache_keeps_the_most_recently_read(hub: Hub, fake: FakeCoop) -> None:
    page = build_receipt_page([FakeReceiptLine("TESTÆBLER", "12,50")], total="12,50", vat="2,50")
    fake.receipts.append(FakeReceipt("rcpt-0000", "2026-01-13T08:00:00Z", "Testbutik", 12.5, page))
    with patch.object(hub_module, "RECEIPT_CACHE_SIZE", 2):
        for receipt_id in ("rcpt-0002", "rcpt-0001", "rcpt-0002", "rcpt-0000", "rcpt-0002"):
            await hub.get_receipt(receipt_id)
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0002")) == 1
    assert len(fake.sent("GET", f"{RECEIPT_PATH}/rcpt-0001")) == 1


async def test_new_tokens_are_stored(
    http: aiohttp.ClientSession, config_url: str, fake: FakeCoop, recorder: Recorder
) -> None:
    hub = make_hub(http, config_url, fake, recorder, logged_in(fake, expires_in=-1))
    await hub.get_list()
    assert len(recorder.stored) == 1
    assert fake.refresh_token_used(recorder.stored[0].refresh_token) is False


async def test_a_refused_refresh_asks_for_login_and_stops_calls(
    http: aiohttp.ClientSession, config_url: str, fake: FakeCoop, recorder: Recorder
) -> None:
    hub = make_hub(http, config_url, fake, recorder, logged_in(fake, expires_in=-1))
    fake.refresh_error = "invalid_grant"
    with pytest.raises(LoginNeeded):
        await hub.get_list()
    assert recorder.login_needed == 1
    assert hub.login_needed
    fake.requests.clear()
    with pytest.raises(LoginNeeded):
        await hub.get_list()
    with pytest.raises(LoginNeeded):
        await hub.add_items(["Testost"])
    with pytest.raises(LoginNeeded):
        await hub.get_receipt("rcpt-0001")
    assert fake.requests == []
    assert recorder.login_needed == 1


async def test_a_listener_hears_every_read(hub: Hub, fake: FakeCoop) -> None:
    heard: list[list[int]] = []
    hub.add_list_listener(lambda items: heard.append([i.id for i in items]))
    await hub.get_list()
    await hub.add_items(["Mælk"])
    await hub.mark_as_shopped(2001)
    await hub.put_back(2001)
    assert len(heard) == 4
    assert heard[0] == [2001, 2002]
    assert len(heard[1]) == 3


async def test_a_removed_listener_hears_nothing(hub: Hub) -> None:
    heard: list[object] = []
    remove = hub.add_list_listener(heard.append)
    remove()
    await hub.get_list()
    assert heard == []


async def test_a_listener_that_raises_does_not_break_the_read(hub: Hub) -> None:
    def broken(items: object) -> None:
        raise RuntimeError("boom")

    hub.add_list_listener(broken)
    assert {i.id for i in await hub.get_list()} == {2001, 2002}


async def test_receipts_are_not_a_list_read(hub: Hub) -> None:
    heard: list[object] = []
    hub.add_list_listener(heard.append)
    await hub.list_receipts()
    assert heard == []
