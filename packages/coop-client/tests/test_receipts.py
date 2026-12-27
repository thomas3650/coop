"""The receipt calls: the list page by page, and one receipt's page, with its id checked first."""

from datetime import datetime, timedelta
from decimal import Decimal

import aiohttp
import pytest
from coop_client.config import RemoteConfiguration
from coop_client.errors import NotFound, TemporaryFailure
from coop_client.receipts import (
    COPENHAGEN,
    MAX_PAGE_BYTES,
    PAGE_PAUSE,
    ReceiptClient,
    ReceiptSummary,
    is_cursor,
    is_receipt_id,
    kroner_to_ore,
    purchase_time,
)
from coop_client.session import CoopSession
from coop_client.tokens import Tokens
from fake_coop import FakeCoop, FakeReceipt

pytest_plugins = ["client_fixtures"]

RECEIPTS = "/receipt-integration/coopdk/mobile-app/v1/receipt"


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
) -> ReceiptClient:
    return ReceiptClient(http, config, session)


async def test_lists_the_latest_receipts(client: ReceiptClient, fake: FakeCoop) -> None:
    receipts = await client.list_receipts()
    assert receipts[0] == ReceiptSummary(
        receipt_id="rcpt-0002",
        purchased_at=datetime(2026, 1, 15, 17, 30, tzinfo=COPENHAGEN),
        store_name="Opdigtet Butik",
        total_ore=4000,
        currency="DKK",
    )
    assert [r.receipt_id for r in receipts] == ["rcpt-0002", "rcpt-0001"]
    (sent,) = fake.requests
    assert (sent.method, sent.path, sent.query) == ("GET", f"{RECEIPTS}/list", {"limit": "25"})
    assert sent.headers["Authorization"].startswith("Bearer ")
    assert sent.headers["User-Agent"].startswith("Dalvik/")
    assert sent.headers["Accept-Language"] == "da-DK"


async def test_the_latest_receipts_send_no_cursor(client: ReceiptClient, fake: FakeCoop) -> None:
    await client.list_receipts()
    await client.list_receipts()
    assert all(set(r.query) == {"limit"} for r in fake.requests)


def _daily(fake: FakeCoop, count: int) -> None:
    """`count` made-up receipts, one a day, newest first, from 1 December 2026 back."""
    newest = datetime(2026, 12, 1, 12, 0)
    fake.receipts = [
        FakeReceipt(
            f"rcpt-{n:04d}",
            (newest - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Opdigtet Butik",
            10.0,
            "<html></html>",
        )
        for n in range(count)
    ]


async def test_the_next_page_sends_the_cursor_it_was_given(
    client: ReceiptClient, fake: FakeCoop
) -> None:
    _daily(fake, 60)
    first = await client.list_receipt_page()
    second = await client.list_receipt_page(first.next_cursor)
    third = await client.list_receipt_page(second.next_cursor)
    assert [len(p.receipts) for p in (first, second, third)] == [25, 25, 10]
    assert third.next_cursor is None
    assert [r.query for r in fake.requests] == [
        {"limit": "25"},
        {"limit": "25", "cursor": "page-25"},
        {"limit": "25", "cursor": "page-50"},
    ]
    assert second.receipts[0].receipt_id == "rcpt-0025"


@pytest.mark.parametrize("omit", [False, True])
async def test_a_null_or_missing_cursor_is_the_last_page(
    client: ReceiptClient, fake: FakeCoop, omit: bool
) -> None:
    fake.omit_last_cursor = omit
    page = await client.list_receipt_page()
    assert page.next_cursor is None
    assert len(page.receipts) == 2


@pytest.mark.parametrize("bad", ["", "a b", "a&limit=1000", "a\n", "x" * 513, "æ"])
async def test_a_cursor_of_another_shape_sends_nothing(
    client: ReceiptClient, fake: FakeCoop, bad: str
) -> None:
    assert not is_cursor(bad)
    with pytest.raises(ValueError, match="cursor"):
        await client.list_receipt_page(bad)
    assert fake.requests == []


@pytest.mark.parametrize("bad", ["", "a b", "x" * 513])
async def test_a_next_cursor_of_another_shape_is_temporary(
    client: ReceiptClient, fake: FakeCoop, bad: str
) -> None:
    fake.forced_cursor = bad
    with pytest.raises(TemporaryFailure):
        await client.list_receipt_page()


@pytest.mark.parametrize("odd", ["a b", "x" * 513, 42])
async def test_the_latest_receipts_ignore_an_odd_cursor(
    client: ReceiptClient, fake: FakeCoop, odd: object
) -> None:
    fake.forced_cursor = odd  # type: ignore[assignment]
    assert len(await client.list_receipts()) == 2


async def test_a_walk_refuses_a_naive_date(client: ReceiptClient, fake: FakeCoop) -> None:
    with pytest.raises(ValueError, match="time zone"):
        await client.list_receipts_since(datetime(2026, 1, 1))
    assert fake.requests == []


def test_the_captured_cursor_shape_is_accepted() -> None:
    assert is_cursor("AbC123+/=_.:-")


async def test_a_walk_stops_at_its_date(client: ReceiptClient, fake: FakeCoop) -> None:
    _daily(fake, 60)
    since = datetime(2026, 11, 1, tzinfo=COPENHAGEN)
    result = await client.list_receipts_since(since, pause=0)
    assert result.complete
    assert len(result.receipts) == 31
    assert all(r.purchased_at >= since for r in result.receipts)
    assert len(fake.requests) == 2


async def test_a_walk_stops_at_the_end_of_the_list(client: ReceiptClient, fake: FakeCoop) -> None:
    _daily(fake, 60)
    since = datetime(2020, 1, 1, tzinfo=COPENHAGEN)
    result = await client.list_receipts_since(since, pause=0)
    assert result.complete
    assert len(result.receipts) == 60
    assert len(fake.requests) == 3


async def test_a_walk_stops_at_its_page_cap(client: ReceiptClient, fake: FakeCoop) -> None:
    _daily(fake, 60)
    since = datetime(2020, 1, 1, tzinfo=COPENHAGEN)
    result = await client.list_receipts_since(since, max_pages=2, pause=0)
    assert not result.complete
    assert len(result.receipts) == 50
    assert len(fake.requests) == 2


async def test_a_walk_pauses_between_pages_only(
    client: ReceiptClient, fake: FakeCoop, monkeypatch: pytest.MonkeyPatch
) -> None:
    pauses: list[float] = []

    async def record(seconds: float) -> None:
        pauses.append(seconds)

    # Only this module's name is replaced; the event loop keeps the real sleep.
    monkeypatch.setattr("coop_client.receipts.sleep", record)
    _daily(fake, 60)
    await client.list_receipts_since(datetime(2020, 1, 1, tzinfo=COPENHAGEN))
    assert pauses == [PAGE_PAUSE] * 2


async def test_gets_a_receipt_page(client: ReceiptClient, fake: FakeCoop) -> None:
    page = await client.get_receipt_page("rcpt-0002")
    assert 'id="newReceiptView"' in page
    assert fake.requests[0].path == f"{RECEIPTS}/rcpt-0002"


@pytest.mark.parametrize(
    "bad",
    ["", "a" * 65, "../list", "a/b", "a?b=c", "a b", "æble", "a%2F", "a.b", "abc\n"],
)
async def test_an_id_of_another_shape_sends_nothing(
    client: ReceiptClient, fake: FakeCoop, bad: str
) -> None:
    assert not is_receipt_id(bad)
    with pytest.raises(ValueError, match="receipt id"):
        await client.get_receipt_page(bad)
    assert fake.requests == []


@pytest.mark.parametrize("good", ["a", "A-z_09", "x" * 64])
def test_ids_of_the_right_shape(good: str) -> None:
    assert is_receipt_id(good)


async def test_a_missing_receipt_is_not_found(client: ReceiptClient) -> None:
    with pytest.raises(NotFound):
        await client.get_receipt_page("no-such-receipt")


def _huge(fake: FakeCoop) -> None:
    page = "<html>" + "x" * (MAX_PAGE_BYTES + 10) + "</html>"
    fake.receipts.append(FakeReceipt("huge", "2026-01-01T10:00:00Z", "Testbutik", 1.0, page))


async def test_a_page_over_1_mb_is_refused(client: ReceiptClient, fake: FakeCoop) -> None:
    _huge(fake)
    with pytest.raises(TemporaryFailure):
        await client.get_receipt_page("huge")


async def test_a_compressed_page_over_1_mb_is_refused(
    client: ReceiptClient, fake: FakeCoop
) -> None:
    _huge(fake)
    fake.compress_receipts = True
    with pytest.raises(TemporaryFailure):
        await client.get_receipt_page("huge")


async def test_a_page_just_under_the_limit_is_read(client: ReceiptClient, fake: FakeCoop) -> None:
    page = "x" * MAX_PAGE_BYTES
    fake.receipts.append(FakeReceipt("big", "2026-01-01T10:00:00Z", "Testbutik", 1.0, page))
    fake.compress_receipts = True
    assert len(await client.get_receipt_page("big")) == MAX_PAGE_BYTES


async def test_a_list_of_unknown_shape_is_temporary(client: ReceiptClient, fake: FakeCoop) -> None:
    fake.receipts[0].timestamp = "yesterday"
    with pytest.raises(TemporaryFailure):
        await client.list_receipts()


async def test_a_server_failure_is_temporary(client: ReceiptClient, fake: FakeCoop) -> None:
    fake.fail_with = 503
    with pytest.raises(TemporaryFailure):
        await client.list_receipts()


def test_the_purchase_time_is_copenhagen_time_despite_the_z() -> None:
    moment = purchase_time("2026-07-01T23:45:00Z")
    assert (moment.date().isoformat(), moment.hour, moment.minute) == ("2026-07-01", 23, 45)
    assert moment.utcoffset() is not None
    assert moment.utcoffset().total_seconds() == 2 * 3600  # type: ignore[union-attr]


@pytest.mark.parametrize("text", ["2026-07-01T23:45:00+02:00", "soon", 5, None])
def test_an_unknown_time_is_refused(text: object) -> None:
    with pytest.raises(TemporaryFailure):
        purchase_time(text)


def test_kroner_become_whole_ore() -> None:
    assert kroner_to_ore(Decimal("1234.56")) == 123456
    assert kroner_to_ore(12) == 1200
    with pytest.raises(TemporaryFailure):
        kroner_to_ore(Decimal("1.005"))
    with pytest.raises(TemporaryFailure):
        kroner_to_ore(True)
