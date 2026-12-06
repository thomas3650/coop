"""The MCP endpoint: MCP's Streamable HTTP transport, stateless, every answer a plain JSON body.

It is off (404) until the owner creates an MCP token. Every request carries that token as a
Bearer token; its SHA-256 digest is compared in constant time with the stored one. A missing or
wrong token is a failed login for Home Assistant's IP ban. The token is never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from http import HTTPStatus
from typing import Any

from aiohttp import web
from homeassistant.components.http.ban import process_wrong_login
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .const import DOMAIN, MCP_PATH, OPT_MCP_TOKEN_DIGEST
from .coordinator import CoopRuntime
from .hub import Hub
from .tools import TOOLS, UnknownTool, call_tool

MAX_BODY = 64 * 1024
SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
LATEST_VERSION = SUPPORTED_VERSIONS[0]
SERVER_INFO = {"name": "coop", "title": "Coop shopping list", "version": "1"}

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


def token_digest(token: str) -> str:
    """The SHA-256 hex digest the entry keeps in place of the token."""
    return hashlib.sha256(token.encode("utf-8", errors="replace")).hexdigest()


def _current(hass: HomeAssistant) -> tuple[Hub, str] | None:
    """The loaded entry's hub and token digest, if the endpoint is on."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        digest = entry.options.get(OPT_MCP_TOKEN_DIGEST)
        runtime = getattr(entry, "runtime_data", None)
        if isinstance(digest, str) and digest and isinstance(runtime, CoopRuntime):
            return runtime.hub, digest
    return None


def _token_matches(request: web.Request, digest: str) -> bool:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return False
    return hmac.compare_digest(token_digest(token.strip()), digest)


def _answer(body: dict[str, Any], status: int = HTTPStatus.OK) -> web.Response:
    return web.Response(
        text=json.dumps(body, ensure_ascii=False),
        status=status,
        content_type="application/json",
    )


def _error(request_id: Any, code: int, message: str, status: int = HTTPStatus.OK) -> web.Response:
    return _answer(
        {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}, status
    )


async def _read_capped(request: web.Request) -> bytes | None:
    """The body, or None if it is larger than MAX_BODY; no more than MAX_BODY + 1 bytes are read."""
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await request.content.read(MAX_BODY + 1 - size)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_BODY:
            return None
        chunks.append(chunk)


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


class CoopMcpView(HomeAssistantView):
    """`POST /api/coop_dk/mcp`, signed in with the MCP token, not with Home Assistant's login."""

    url = MCP_PATH
    name = "api:coop_dk:mcp"
    requires_auth = False

    async def _gate(self, request: web.Request) -> tuple[Hub | None, web.Response | None]:
        current = _current(request.app[KEY_HASS])
        if current is None:
            return None, web.Response(status=HTTPStatus.NOT_FOUND)
        hub, digest = current
        if not _token_matches(request, digest):
            await process_wrong_login(request)
            return None, web.Response(
                status=HTTPStatus.UNAUTHORIZED, headers={"WWW-Authenticate": "Bearer"}
            )
        return hub, None

    async def get(self, request: web.Request) -> web.Response:
        """No server-sent events: GET is not offered."""
        _, refused = await self._gate(request)
        if refused is not None:
            return refused
        return web.Response(status=HTTPStatus.METHOD_NOT_ALLOWED, headers={"Allow": "POST"})

    async def post(self, request: web.Request) -> web.Response:
        hub, refused = await self._gate(request)
        if refused is not None:
            return refused
        assert hub is not None  # noqa: S101 - _gate answers one or the other
        body = await _read_capped(request)
        if body is None:
            return _error(
                None,
                INVALID_REQUEST,
                "The request is too large",
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
        try:
            message = json.loads(body)
        except ValueError, RecursionError:
            return _error(None, PARSE_ERROR, "Parse error", HTTPStatus.BAD_REQUEST)
        return await _handle(hub, message)


async def _handle(hub: Hub, message: Any) -> web.Response:
    if not isinstance(message, dict):
        # A JSON array would be a batch, which this server does not take.
        return _error(None, INVALID_REQUEST, "Invalid request", HTTPStatus.BAD_REQUEST)
    if "method" not in message and "id" in message and ("result" in message or "error" in message):
        # A client's answer to a server request; this server sends none, so it is only taken.
        return web.Response(status=HTTPStatus.ACCEPTED)
    method = message.get("method")
    params = message.get("params")
    if params is None:
        params = {}
    if (
        message.get("jsonrpc") != "2.0"
        or not isinstance(method, str)
        or not isinstance(params, dict)
    ):
        request_id = message.get("id") if _valid_id(message.get("id")) else None
        return _error(request_id, INVALID_REQUEST, "Invalid request", HTTPStatus.BAD_REQUEST)
    if "id" not in message:
        # A notification gets no answer; none of them asks this server to do anything.
        return web.Response(status=HTTPStatus.ACCEPTED)
    request_id = message["id"]
    if not _valid_id(request_id):
        return _error(None, INVALID_REQUEST, "Invalid request", HTTPStatus.BAD_REQUEST)

    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in SUPPORTED_VERSIONS else LATEST_VERSION
        return _result(
            request_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": (
                    "Tools for the family's shared Coop shopping list and the owner's Coop "
                    "receipts. Add several items in one add_item call."
                ),
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str):
            return _error(request_id, INVALID_PARAMS, "The tool's name is missing")
        try:
            return _result(request_id, await call_tool(hub, name, params.get("arguments")))
        except UnknownTool:
            return _error(request_id, INVALID_PARAMS, "Unknown tool")
    return _error(request_id, METHOD_NOT_FOUND, "Method not found")


def _result(request_id: Any, result: dict[str, Any]) -> web.Response:
    return _answer({"jsonrpc": "2.0", "id": request_id, "result": result})
