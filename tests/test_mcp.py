"""The MCP endpoint, through Home Assistant's HTTP server, against the fake Coop."""

import asyncio
import hashlib
import json
import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from aiohttp import ClientResponse
from aiohttp.test_utils import TestClient
from coop_helpers import InFlight, PageClock, daily_receipts, logged_in, no_page_pause
from fake_coop import LIST_PATH, RECEIPT_PATH, FakeCoop, FakeReceipt
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.coop_dk.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_REFRESH_AT,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    MCP_PATH,
    OPT_MCP_TOKEN_DIGEST,
)

pytest_plugins = ["coop_fixtures"]

type ClientFactory = Callable[[], Awaitable[TestClient[Any, Any]]]

TOOL_NAMES = {
    "get_shared_list",
    "add_item",
    "mark_as_shopped",
    "put_back",
    "list_receipts",
    "get_receipt",
}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load integrations from custom_components."""


@pytest.fixture
def token() -> str:
    return secrets.token_urlsafe(32)


def make_entry(
    fake: FakeCoop, token: str | None, *, data: dict[str, Any] | None = None, **tokens: Any
) -> MockConfigEntry:
    held = logged_in(fake, **tokens)
    return MockConfigEntry(
        domain=DOMAIN,
        title="Coop",
        data={
            **(data or {}),
            CONF_INSTALLATION_ID: "TestInstallation0000001",
            CONF_ACCESS_TOKEN: held.access_token,
            CONF_REFRESH_TOKEN: held.refresh_token,
            CONF_EXPIRES_AT: held.expires_at,
            CONF_REFRESH_AT: held.refresh_at,
            CONF_LIST_ID: 1001,
        },
        options=(
            {}
            if token is None
            else {OPT_MCP_TOKEN_DIGEST: hashlib.sha256(token.encode()).hexdigest()}
        ),
    )


async def load(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


@pytest.fixture
async def entry(hass: HomeAssistant, ha_http: Any, fake: FakeCoop, token: str) -> MockConfigEntry:
    loaded = make_entry(fake, token)
    await load(hass, loaded)
    fake.requests.clear()
    return loaded


@pytest.fixture
async def client(
    entry: MockConfigEntry, hass_client_no_auth: ClientFactory
) -> AsyncIterator[TestClient[Any, Any]]:
    yield await hass_client_no_auth()


class Mcp:
    def __init__(self, client: TestClient[Any, Any], token: str) -> None:
        self.client = client
        self.token = token
        self._next = 0

    async def post(self, body: Any, *, token: str | None = None) -> ClientResponse:
        return await self.client.post(
            MCP_PATH,
            data=body if isinstance(body, bytes) else json.dumps(body),
            headers={
                "Authorization": f"Bearer {self.token if token is None else token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )

    async def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._next += 1
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next, "method": method}
        if params is not None:
            message["params"] = params
        response = await self.post(message)
        assert response.status == 200
        answer: dict[str, Any] = await response.json()
        assert answer["id"] == self._next
        return answer

    async def call(self, name: str, arguments: Any = None) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        result: dict[str, Any] = (await self.rpc("tools/call", params))["result"]
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        assert result["content"][0]["type"] == "text"
        return result


@pytest.fixture
def mcp(client: TestClient[Any, Any], token: str) -> Mcp:
    return Mcp(client, token)


# The way in.


async def test_off_without_an_mcp_token(
    hass: HomeAssistant,
    ha_http: Any,
    fake: FakeCoop,
    hass_client_no_auth: ClientFactory,
) -> None:
    await load(hass, make_entry(fake, None))
    client = await hass_client_no_auth()
    assert (await client.post(MCP_PATH, json={})).status == 404
    assert (await client.get(MCP_PATH)).status == 404


async def test_an_entry_with_a_stored_configuration_address_ignores_it(
    hass: HomeAssistant,
    ha_http: Any,
    fake: FakeCoop,
    token: str,
    hass_client_no_auth: ClientFactory,
) -> None:
    """Entries made before the address became a constant still hold it; the constant is used."""
    stored = {"config_url": "https://coop.invalid/appconfig/v1/AppConfiguration"}
    await load(hass, make_entry(fake, token, data=stored))
    mcp = Mcp(await hass_client_no_auth(), token)
    assert (await mcp.call("get_shared_list"))["isError"] is False
    assert fake.sent("GET", "/appconfig/v1/AppConfiguration") != []


async def test_off_without_an_entry(
    hass: HomeAssistant, hass_client_no_auth: ClientFactory
) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_client_no_auth()
    assert (await client.post(MCP_PATH, json={})).status == 404


async def test_off_after_unload(hass: HomeAssistant, entry: MockConfigEntry, mcp: Mcp) -> None:
    assert (await mcp.post({"jsonrpc": "2.0", "id": 1, "method": "ping"})).status == 200
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert (await mcp.post({"jsonrpc": "2.0", "id": 1, "method": "ping"})).status == 404


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer wrong-token", "bearer\twrong"],
)
async def test_a_missing_or_wrong_token_is_refused_and_counted(
    client: TestClient[Any, Any], fake: FakeCoop, authorization: str | None
) -> None:
    headers = {} if authorization is None else {"Authorization": authorization}
    with patch("custom_components.coop_dk.mcp.process_wrong_login", new=AsyncMock()) as wrong_login:
        response = await client.post(
            MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers
        )
        get = await client.get(MCP_PATH, headers=headers)
    assert response.status == 401
    assert get.status == 401
    assert wrong_login.await_count == 2
    assert fake.requests == []


async def test_the_token_counts_only_as_a_bearer_token(
    client: TestClient[Any, Any], token: str
) -> None:
    for authorization in (f"Basic {token}", f"Token {token}", token):
        response = await client.post(
            MCP_PATH,
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Authorization": authorization},
        )
        assert response.status == 401


async def test_the_token_is_never_logged(
    mcp: Mcp, token: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await mcp.post({"jsonrpc": "2.0", "id": 1, "method": "ping"}, token=token + "x")
    await mcp.call("get_shared_list")
    assert token not in caplog.text


async def test_get_is_not_offered(mcp: Mcp, token: str) -> None:
    response = await mcp.client.get(MCP_PATH, headers={"Authorization": f"Bearer {token}"})
    assert response.status == 405


# JSON-RPC.


@pytest.mark.parametrize(
    ("asked", "answered"),
    [("2025-06-18", "2025-06-18"), ("2025-03-26", "2025-03-26"), ("1999-01-01", "2025-11-25")],
)
async def test_initialize(mcp: Mcp, asked: str, answered: str) -> None:
    answer = await mcp.rpc(
        "initialize",
        {"protocolVersion": asked, "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
    )
    result = answer["result"]
    assert answer["jsonrpc"] == "2.0"
    assert result["protocolVersion"] == answered
    assert "tools" in result["capabilities"]
    assert result["serverInfo"]["name"] == "coop"


async def test_ping(mcp: Mcp) -> None:
    assert (await mcp.rpc("ping"))["result"] == {}


async def test_a_notification_is_taken_without_an_answer(mcp: Mcp, fake: FakeCoop) -> None:
    response = await mcp.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert response.status == 202
    assert await response.read() == b""
    response = await mcp.post(
        {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "get_shared_list"}}
    )
    assert response.status == 202
    assert fake.requests == []


async def test_an_unknown_method(mcp: Mcp) -> None:
    assert (await mcp.rpc("resources/list"))["error"]["code"] == -32601


async def test_an_unknown_tool(mcp: Mcp, fake: FakeCoop) -> None:
    answer = await mcp.rpc("tools/call", {"name": "delete_item", "arguments": {"item_id": 2001}})
    assert answer["error"]["code"] == -32602
    assert fake.requests == []


async def test_malformed_json(mcp: Mcp) -> None:
    response = await mcp.post(b'{"jsonrpc": "2.0", "id": 1, "method": ')
    assert response.status == 400
    assert (await response.json())["error"]["code"] == -32700


@pytest.mark.parametrize(
    "body",
    [
        [{"jsonrpc": "2.0", "id": 1, "method": "ping"}],
        {"id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1, "method": 5},
        {"jsonrpc": "2.0", "id": True, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": [1]},
        "ping",
    ],
)
async def test_a_request_of_the_wrong_shape(mcp: Mcp, body: Any) -> None:
    response = await mcp.post(body)
    assert response.status == 400
    assert (await response.json())["error"]["code"] == -32600


async def test_an_oversized_body_is_refused(mcp: Mcp, fake: FakeCoop) -> None:
    names = ["x" * 99] * 700
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "add_item", "arguments": {"names": names}},
        }
    ).encode()
    assert len(body) > 64 * 1024
    assert (await mcp.post(body)).status == 413

    async def chunks() -> AsyncIterator[bytes]:
        for start in range(0, len(body), 4096):
            yield body[start : start + 4096]

    response = await mcp.client.post(
        MCP_PATH, data=chunks(), headers={"Authorization": f"Bearer {mcp.token}"}
    )
    assert response.status == 413
    assert fake.requests == []


# The tools.


async def test_tools_list_holds_exactly_the_six_tools(mcp: Mcp) -> None:
    tools = (await mcp.rpc("tools/list"))["result"]["tools"]
    assert {t["name"] for t in tools} == TOOL_NAMES
    for tool in tools:
        assert not any(word in tool["name"] for word in ("delete", "clear", "rename", "remove"))
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False
        assert tool["description"]


async def test_get_shared_list(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("get_shared_list")
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "open": [{"id": 2001, "name": "Testmælk", "amount": 1}],
        "shopped": [{"id": 2002, "name": "Opdigtet brød", "amount": 1}],
    }
    assert fake.sent("GET", f"{LIST_PATH}/1001/items")


async def test_add_item_adds_trimmed_names_in_one_call(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("add_item", {"names": ["  Testost ", "Opdigtet kaffe"]})
    content = result["structuredContent"]
    assert [i["name"] for i in content["added"]] == ["Testost", "Opdigtet kaffe"]
    assert {i["name"] for i in content["open"]} == {"Testmælk", "Testost", "Opdigtet kaffe"}
    bulk = fake.sent("POST", f"{LIST_PATH}/1001/items/bulk")
    assert len(bulk) == 1
    assert bulk[0].body == [
        {"name": "Testost", "amount": 1},
        {"name": "Opdigtet kaffe", "amount": 1},
    ]


async def test_mark_as_shopped_and_put_back(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("mark_as_shopped", {"item_id": 2001})
    assert result["isError"] is False
    assert fake.lists[1001].items[2001].state == "Completed"
    assert {i["id"] for i in result["structuredContent"]["shopped"]} == {2001, 2002}

    result = await mcp.call("put_back", {"item_id": 2002})
    assert fake.lists[1001].items[2002].state == "Normal"
    assert [i["id"] for i in result["structuredContent"]["open"]] == [2002]


async def test_marking_an_absent_item_is_refused(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("mark_as_shopped", {"item_id": 2002})
    assert result["isError"] is True
    assert "2002" in result["structuredContent"]["error"]
    assert fake.sent("PUT") == []


async def test_list_receipts(mcp: Mcp) -> None:
    result = await mcp.call("list_receipts")
    receipts = result["structuredContent"]["receipts"]
    assert receipts[0] == {
        "receipt_id": "rcpt-0002",
        "purchased_at": "2026-01-15T17:30:00+01:00",
        "store_name": "Opdigtet Butik",
        "total_ore": 4000,
        "total_kroner": "40.00",
        "currency": "DKK",
    }
    assert len(receipts) == 2
    assert set(result["structuredContent"]) == {"receipts"}


@pytest.fixture
def no_pause(monkeypatch: pytest.MonkeyPatch) -> PageClock:
    return no_page_pause(monkeypatch)


async def test_list_receipts_since_a_date(mcp: Mcp, fake: FakeCoop, no_pause: None) -> None:
    daily_receipts(fake, 60)
    result = await mcp.call("list_receipts", {"since": "2026-11-01"})
    assert result["isError"] is False
    content = result["structuredContent"]
    assert content["complete"] is True
    assert len(content["receipts"]) == 31
    assert content["receipts"][-1]["purchased_at"] == "2026-11-01T12:00:00+01:00"
    assert content["receipts"][0] == {
        "receipt_id": "rcpt-0000",
        "purchased_at": "2026-12-01T12:00:00+01:00",
        "store_name": "Opdigtet Butik",
        "total_ore": 4000,
        "total_kroner": "40.00",
        "currency": "DKK",
    }
    assert {r.path for r in fake.requests} == {f"{RECEIPT_PATH}/list"}


async def test_since_is_midnight_in_copenhagen(mcp: Mcp, fake: FakeCoop, no_pause: None) -> None:
    daily_receipts(fake, 3)
    # Purchase times are Copenhagen time. Midnight in UTC would be 01:00 here and leave out 00:30.
    fake.receipts[2].timestamp = "2026-11-30T00:30:00Z"
    fake.receipts.append(FakeReceipt("rcpt-old", "2026-11-29T23:59:00Z", "Testbutik", 1.0, ""))
    result = await mcp.call("list_receipts", {"since": "2026-11-30"})
    ids = [r["receipt_id"] for r in result["structuredContent"]["receipts"]]
    assert ids == ["rcpt-0000", "rcpt-0001", "rcpt-0002"]


async def test_since_today_is_taken(mcp: Mcp, fake: FakeCoop, no_pause: None) -> None:
    today = datetime.now(ZoneInfo("Europe/Copenhagen")).date().isoformat()
    result = await mcp.call("list_receipts", {"since": today})
    assert result["isError"] is False
    assert result["structuredContent"] == {"receipts": [], "complete": True}


async def test_a_walk_at_its_cap_is_not_complete(mcp: Mcp, fake: FakeCoop, no_pause: None) -> None:
    daily_receipts(fake, 300)
    result = await mcp.call("list_receipts", {"since": "2020-01-01"})
    content = result["structuredContent"]
    assert content["complete"] is False
    assert len(content["receipts"]) == 250


async def test_the_list_receipts_description_names_the_cap(mcp: Mcp) -> None:
    tools = (await mcp.rpc("tools/list"))["result"]["tools"]
    tool = next(t for t in tools if t["name"] == "list_receipts")
    assert "250" in tool["description"]
    assert "latest date" in tool["description"]
    assert set(tool["inputSchema"]["properties"]) == {"since"}
    assert "required" not in tool["inputSchema"]


async def test_get_receipt_gives_purchase_details_only(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("get_receipt", {"receipt_id": "rcpt-0002"})
    content = result["structuredContent"]
    assert content["parsed"] is True
    assert "warning" not in content
    assert content["total_ore"] == 4000
    assert content["vat_kroner"] == "8.00"
    milk = content["lines"][0]
    assert milk["quantity"] == 2
    assert milk["unit_price_ore"] == 1295
    assert milk["line_total_kroner"] == "25.90"
    assert milk["discounts"] == [
        {"label": "Rabat 2 stk", "amount_ore": -590, "amount_kroner": "-5.90"}
    ]
    text = result["content"][0]["text"]
    for private in ("9999000011", "5550001", "777123", "Testvej", "12345678", "XXXX"):
        assert private not in text

    fake.requests.clear()
    again = await mcp.call("get_receipt", {"receipt_id": "rcpt-0002"})
    assert again["structuredContent"] == content
    assert fake.requests == []


async def test_get_receipt_returns_lines_and_warning_on_small_mismatch(
    mcp: Mcp, fake: FakeCoop
) -> None:
    from dataclasses import replace

    from fake_coop import FakeReceiptLine, build_receipt_page

    page = build_receipt_page(
        lines=[
            FakeReceiptLine(
                "2 x TESTØL", "29,90", "14,95", [("Rabat", "-4,90"), ("Rabat", "-0,02")]
            ),
            FakeReceiptLine("2 x PANT", "2,00", "1,00"),
        ],
        total="27,00",
        vat="5,40",
    )
    fake.receipts[1] = replace(fake.receipts[1], total_value=27.0, page=page)
    result = await mcp.call("get_receipt", {"receipt_id": fake.receipts[1].receipt_id})
    content = result["structuredContent"]
    assert content["parsed"] is True
    assert content["warning"] == "the lines do not add up to the total (off by -0.02 kr)"
    assert [line["text"] for line in content["lines"]] == ["TESTØL", "PANT"]


INVALID = [
    ("get_shared_list", {"extra": 1}),
    ("get_shared_list", [1]),
    ("list_receipts", {"limit": 5}),
    ("list_receipts", {"since": "2026-11-01", "limit": 5}),
    ("list_receipts", {"since": "2026-1-1"}),
    ("list_receipts", {"since": "20260101"}),
    ("list_receipts", {"since": "2026-W01-1"}),
    ("list_receipts", {"since": "2026-02-30"}),
    ("list_receipts", {"since": "2026-01-01T00:00"}),
    ("list_receipts", {"since": "2026-01-01\n"}),
    ("list_receipts", {"since": "２０２６-01-01"}),
    ("list_receipts", {"since": "2999-01-01"}),
    ("list_receipts", {"since": 20260101}),
    ("list_receipts", {"since": None}),
    ("add_item", {}),
    ("add_item", {"names": []}),
    ("add_item", {"names": "Testost"}),
    ("add_item", {"names": ["x"] * 51}),
    ("add_item", {"names": [""]}),
    ("add_item", {"names": ["   "]}),
    ("add_item", {"names": ["x" * 101]}),
    ("add_item", {"names": [5]}),
    ("add_item", {"names": ["Testost"], "amount": 2}),
    ("mark_as_shopped", {}),
    ("mark_as_shopped", {"item_id": "2001"}),
    ("mark_as_shopped", {"item_id": True}),
    ("mark_as_shopped", {"item_id": 0}),
    ("mark_as_shopped", {"item_id": -1}),
    ("mark_as_shopped", {"item_id": 2001.0}),
    ("mark_as_shopped", {"item_id": 2**64}),
    ("put_back", {"item_id": None}),
    ("get_receipt", {"receipt_id": "../list"}),
    ("get_receipt", {"receipt_id": "a" * 65}),
    ("get_receipt", {"receipt_id": ""}),
    ("get_receipt", {"receipt_id": 7}),
]


@pytest.mark.parametrize(("name", "arguments"), INVALID)
async def test_invalid_input_is_refused_before_coop(
    mcp: Mcp, fake: FakeCoop, name: str, arguments: Any
) -> None:
    result = await mcp.call(name, arguments)
    assert result["isError"] is True
    assert result["structuredContent"]["error"].startswith("Invalid input")
    assert fake.requests == []


async def test_a_name_of_100_characters_is_taken(mcp: Mcp, fake: FakeCoop) -> None:
    result = await mcp.call("add_item", {"names": [" " + "x" * 100 + " "] * 50})
    assert result["isError"] is False


async def test_a_coop_failure_is_a_tool_error(mcp: Mcp, fake: FakeCoop, token: str) -> None:
    fake.fail_with = 500
    result = await mcp.call("get_shared_list")
    assert result["isError"] is True
    assert "Try again later" in result["structuredContent"]["error"]


async def test_a_refused_refresh_asks_for_login_and_stops_calls(
    hass: HomeAssistant,
    ha_http: Any,
    fake: FakeCoop,
    token: str,
    hass_client_no_auth: ClientFactory,
) -> None:
    entry = make_entry(fake, token, expires_in=-1)
    fake.refresh_error = "invalid_grant"
    await load(hass, entry)  # the setup's read is refused, and asks for a new login
    mcp = Mcp(await hass_client_no_auth(), token)

    result = await mcp.call("get_shared_list")
    assert result["isError"] is True
    assert "log in again" in result["structuredContent"]["error"]
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]

    fake.requests.clear()
    assert (await mcp.call("add_item", {"names": ["Testost"]}))["isError"] is True
    assert fake.requests == []


async def test_new_tokens_reach_the_entry(
    hass: HomeAssistant,
    ha_http: Any,
    fake: FakeCoop,
    token: str,
    hass_client_no_auth: ClientFactory,
) -> None:
    entry = make_entry(fake, token, expires_in=-1)
    old_refresh = entry.data[CONF_REFRESH_TOKEN]
    await load(hass, entry)  # the setup's read refreshes the expired access token
    mcp = Mcp(await hass_client_no_auth(), token)
    assert (await mcp.call("get_shared_list"))["isError"] is False
    assert entry.data[CONF_REFRESH_TOKEN] != old_refresh
    assert fake.refresh_token_used(old_refresh)
    assert not fake.refresh_token_used(entry.data[CONF_REFRESH_TOKEN])
    assert entry.options[OPT_MCP_TOKEN_DIGEST] == hashlib.sha256(token.encode()).hexdigest()


# The MCP tools and the to-do entity together.


def open_items(hass: HomeAssistant) -> str:
    state = hass.states.get("todo.coop_shared_list")
    assert state is not None
    return str(state.state)


async def test_an_mcp_change_shows_on_the_to_do_entity_at_once(
    hass: HomeAssistant, entry: MockConfigEntry, mcp: Mcp, fake: FakeCoop
) -> None:
    assert open_items(hass) == "1"
    assert (await mcp.call("add_item", {"names": ["Testost"]}))["isError"] is False
    await hass.async_block_till_done()
    assert open_items(hass) == "2"
    assert (await mcp.call("mark_as_shopped", {"item_id": 2001}))["isError"] is False
    await hass.async_block_till_done()
    assert open_items(hass) == "1"
    # The tools' own reads, after each write; the entity costs none.
    assert len(fake.sent("GET", f"{LIST_PATH}/1001/items")) == 2


async def test_the_coordinator_and_the_tools_call_coop_one_at_a_time(
    hass: HomeAssistant, entry: MockConfigEntry, mcp: Mcp, fake: FakeCoop, in_flight: InFlight
) -> None:
    in_flight.delay = 0.02
    coordinator = entry.runtime_data.coordinator
    results = await asyncio.gather(
        coordinator.async_refresh(),
        mcp.call("get_shared_list"),
        Mcp(mcp.client, mcp.token).call("add_item", {"names": ["Testost"]}),
    )
    assert results[1]["isError"] is False
    assert results[2]["isError"] is False
    assert in_flight.most == 1
    assert len(fake.requests) >= 4
