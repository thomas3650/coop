"""A fake Coop: the remote configuration, the login, the shared list and the receipts, in memory.

Every value is made up. Its remote configuration points every endpoint at the fake's own address,
so a client is aimed at it by one URL. Tests run it in-process; `python scripts/fake_coop.py` runs
it on 127.0.0.1 for a dev Home Assistant.

It records every request it gets, so a test can assert what a client sent and what it did not.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import secrets
from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from aiohttp import web

CLIENT_ID = "mobile-app"
REDIRECT_URI = "https://mobile-app/auth-redirect"
SCOPE = "co2 eventlog shopping-list device-consent offline_access openid legacy-low-security"
ACCESS_TOKEN_LIFETIME = 604799
RECEIPT_PATH = "/receipt-integration/coopdk/mobile-app/v1/receipt"
LIST_PATH = "/shopping-list/mobile-app/v1/shopping-lists"
STAMP = "2026-01-15T09:00:00.000Z"
# Coop's csrf cookie names end in a number; the number here is made up.
LOGIN_CSRF_COOKIE = "oauth2_authentication_csrf_4242424242"
CONSENT_CSRF_COOKIE = "oauth2_consent_csrf_4242424242"
SESSION_COOKIE = "oauth2_authentication_session"
CSRF_LIFETIME = 1800
SESSION_LIFETIME = 63072000
WEB_VIEW_APP = "dk.coop.coopplus"
EMAIL_BODY_KEYS = {"memberId", "emailOrPhone", "hasLoginHint"}
MITID_HAND_OFF = "https://app.coop.dk/mitid-authentication"
DEEP_LINK = "coop-member://callback/mitid-result"


@dataclass
class RecordedRequest:
    """One request the fake received."""

    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    form: dict[str, str] | None = None
    body: Any = None


@dataclass
class FakeLogin:
    """One login through the login pages, from its authorize request to its code."""

    params: dict[str, str]
    csrf: str
    session: str | None = None
    consent_csrf: str | None = None


@dataclass
class FakeItem:
    id: int
    name: str
    amount: int = 1
    state: str = "Normal"
    category_id: int = 99
    category_name: str = "Andet"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "categoryId": self.category_id,
            "name": self.name,
            "amount": self.amount,
            "state": self.state,
            "modifiedDate": STAMP,
            "createdDate": STAMP,
            "suggestionProductId": "",
            "categoryName": self.category_name,
        }


@dataclass
class FakeList:
    id: int
    name: str
    items: dict[int, FakeItem] = field(default_factory=dict)
    share_type: str = "Shared"
    permission: str = "Owner"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "permission": self.permission,
            "shareType": self.share_type,
            "itemsCount": sum(1 for i in self.items.values() if i.state == "Normal"),
            "modifiedDate": STAMP,
            "createdDate": STAMP,
            "subscribersCount": 0,
        }


@dataclass
class FakeReceiptLine:
    text: str
    line_total: str
    unit_price: str | None = None
    discounts: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class FakeReceipt:
    receipt_id: str
    timestamp: str
    store_name: str
    total_value: float
    page: str


def build_receipt_page(
    lines: list[FakeReceiptLine],
    *,
    total: str,
    vat: str,
    till_total: str | None = None,
    total_rows: list[tuple[str, str, bool]] | None = None,
    include_total: bool = True,
    include_vat: bool = True,
    include_items: bool = True,
    include_till: bool = True,
) -> str:
    """A made-up receipt page with the structure of the app's receipt page.

    Amounts are Danish text (`1.234,56`). `total_rows` are (label, amount, is bonus breakdown).
    The page also carries a made-up member number, store address, CVR, transaction number and
    payment line, as the real page does, so a test can check that a parse drops them.
    """
    kroner, _, ore = total.rpartition(",")
    rows = []
    for line in lines:
        rows.append(f"<tr><td>{line.text}</td><td>{line.line_total}</td></tr>")
        if line.unit_price is not None:
            rows.append(f'<tr><td colspan="2">á {line.unit_price}</td></tr>')
        for label, amount in line.discounts:
            rows.append(f'<tr class="receipt-table-subitem"><td>{label}</td><td>{amount}</td></tr>')
    info = []
    for label, amount, bonus in total_rows or []:
        css = ' class="expandable-bonus-row"' if bonus else ""
        info.append(f"<tr{css}><td>{label}</td><td>{amount}</td></tr>")
    parts = [
        "<!DOCTYPE html><html><head><title>Kvittering</title>",
        "<style>.receipt-table td { padding: 0 }</style>",
        "<script>var ignored = 'AT BETALE 999,99';</script></head><body>",
        '<div id="newReceiptView">',
        '<div class="store-info">Opdigtet Butik, Testvej 1, 9999 Testby, CVR 12345678</div>',
    ]
    if include_total:
        parts.append(
            '<div class="paid-total">I alt <span class="paid-total-price">'
            f'{kroner}<span class="paid-total-price-coin">,{ore}</span></span> kr.</div>'
        )
    if include_vat:
        parts.append(f'<div class="tax"><span class="tax-label">Heraf moms {vat}</span></div>')
    parts.append(f'<table class="total-info">{"".join(info)}</table>')
    if include_items:
        parts.append(f'<table class="receipt-table">{"".join(rows)}</table>')
    parts += [
        (
            '<table class="payment-info-table"><tr><td>Betalingskort XXXX 0000</td>'
            f"<td>{total}</td></tr></table>"
        ),
        '<div class="member">Medlemsnummer 9999000011</div>',
        '<div class="numbers">Transaktion 5550001 Kvitteringsnr. 777123</div>',
        "</div>",
    ]
    if include_till:
        till = [f"{line.text}    {line.line_total}" for line in lines]
        till += [f"{label}    {amount}" for line in lines for label, amount in line.discounts]
        till.append(f"AT BETALE    {till_total if till_total is not None else total}")
        till.append("Medlemsnummer 9999000011")
        parts.append('<div id="oldReceiptView"><pre>' + "\n".join(till) + "</pre></div>")
    parts.append("</body></html>")
    return "".join(parts)


def _default_receipts() -> list[FakeReceipt]:
    first = build_receipt_page(
        [
            FakeReceiptLine("2 x TESTMÆLK", "25,90", "12,95", [("Rabat 2 stk", "-5,90")]),
            FakeReceiptLine("OPDIGTET RUGBRØD", "20,00"),
        ],
        total="40,00",
        vat="8,00",
        total_rows=[("Rabat i alt", "-5,90", False)],
    )
    second = build_receipt_page([FakeReceiptLine("TESTÆBLER", "12,50")], total="12,50", vat="2,50")
    return [
        FakeReceipt("rcpt-0002", "2026-01-15T17:30:00Z", "Opdigtet Butik", 40.0, first),
        FakeReceipt("rcpt-0001", "2026-01-14T09:05:00Z", "Testbyens Marked", 12.5, second),
    ]


def _default_lists() -> dict[int, FakeList]:
    shared = FakeList(
        1001,
        "Testlisten",
        {
            2001: FakeItem(2001, "Testmælk"),
            2002: FakeItem(2002, "Opdigtet brød", state="Completed"),
        },
    )
    return {shared.id: shared}


LOGIN_PAGE = "<!DOCTYPE html><html><body><h1>Opdigtet login</h1></body></html>"
BOT_CHECK_PAGE = "<!DOCTYPE html><html><body>A made-up bot check challenge</body></html>"


def _redirect(request: web.Request, path: str, query: dict[str, str]) -> web.Response:
    location = f"{request.url.origin()}{path}?{urlencode(query)}"
    return web.Response(status=302, headers={"Location": location})


def _set_login_cookie(response: web.Response, name: str, value: str, max_age: int) -> None:
    # Capture 1 shows `Path=/` on the auth host, which is not the login pages' host, so the login
    # pages never get these cookies. The fake serves both on one origin; `/oauth2` stands in for
    # the separate host.
    response.set_cookie(
        name, value, max_age=max_age, path="/oauth2", httponly=True, samesite="None"
    )


def _is_email_body(body: Any) -> bool:
    """The email call's body as the login page sends it on a login by email."""
    return (
        isinstance(body, dict)
        and set(body) == EMAIL_BODY_KEYS
        and body["memberId"] is None
        and body["hasLoginHint"] is False
        and isinstance(body["emailOrPhone"], str)
        and bool(body["emailOrPhone"])
    )


def challenge_of(verifier: str) -> str:
    """The PKCE S256 challenge of a verifier."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class FakeCoop:
    """The state and the switches of one fake Coop."""

    def __init__(self) -> None:
        self.requests: list[RecordedRequest] = []
        # Answer every request with this status, and `fail_body` as JSON, when set.
        self.fail_with: int | None = None
        self.fail_body: Any = {}
        # Answer refresh requests with 400 and this error when set.
        self.refresh_error: str | None = None
        self.omit_refresh_token = False
        # Leave the access token out of token answers, so the answer cannot be read.
        self.omit_access_token = False
        self.token_delay = 0.0
        self.compress_receipts = False
        # The last page of the receipt list leaves `nextCursor` out instead of sending null.
        self.omit_last_cursor = False
        # Send this as every page's `nextCursor`, whatever the page, when set.
        self.forced_cursor: str | None = None
        # Answer every Bearer call with 401, whatever the token.
        self.reject_bearer = False
        # Answer the login as capture 1 measured it, page by page; off, the authorize request
        # answers with a code at once.
        self.login_pages = False
        # The login page and the email call answer 403 with a bot check's challenge.
        self.login_bot_check = False
        # The email call answers this status, with `{"error": "fake"}`, when set.
        self.login_email_status: int | None = None
        # The email call answers 200 with this JSON instead of `{redirectTo}`, when set.
        self.login_email_shape: Any | None = None
        self.lists = _default_lists()
        self.receipts = _default_receipts()
        self._next_id = 3000
        self._codes: dict[str, str] = {}
        self._refresh_tokens: dict[str, bool] = {}
        self._access_tokens: set[str] = set()
        self._logins: dict[str, FakeLogin] = {}
        self._login_verifiers: dict[str, str] = {}
        self._consent_challenges: dict[str, str] = {}
        self._consent_verifiers: dict[str, str] = {}
        self._session_cookie: str | None = None

    # Switches and helpers for tests.

    def prime_code(self, code: str, verifier: str) -> None:
        """Make `code` exchangeable with `verifier`, as if a login had just ended."""
        self._codes[code] = challenge_of(verifier)

    def issue_tokens(self) -> tuple[str, str]:
        """An access token and a refresh token, as a finished login would hold."""
        return self._mint()

    def revoke_access_tokens(self) -> None:
        """Every access token issued so far now answers 401."""
        self._access_tokens.clear()

    def refresh_token_used(self, refresh_token: str) -> bool:
        return self._refresh_tokens.get(refresh_token, False)

    def issued_session_cookie(self) -> str | None:
        """The value of the last `oauth2_authentication_session` cookie the fake set."""
        return self._session_cookie

    def sent(self, method: str, path_prefix: str = "") -> list[RecordedRequest]:
        return [r for r in self.requests if r.method == method and r.path.startswith(path_prefix)]

    def _mint(self) -> tuple[str, str]:
        access = "fake-at-" + secrets.token_hex(8)
        refresh = "fake-rt-" + secrets.token_hex(8)
        self._access_tokens.add(access)
        self._refresh_tokens[refresh] = False
        return access, refresh

    def _token_answer(self) -> dict[str, Any]:
        access, refresh = self._mint()
        answer: dict[str, Any] = {
            "access_token": access,
            "expires_in": ACCESS_TOKEN_LIFETIME,
            "id_token": "fake-id-token",
            "refresh_token": refresh,
            "scope": SCOPE,
            "token_type": "bearer",
        }
        if self.omit_refresh_token:
            del answer["refresh_token"]
        if self.omit_access_token:
            del answer["access_token"]
        return answer

    # The app.

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._record])
        app.router.add_get("/appconfig/v1/AppConfiguration", self._config)
        app.router.add_get("/oauth2/auth", self._authorize)
        app.router.add_post("/oauth2/token", self._token)
        # The auth and idp hosts' login pages, on the fake's one origin.
        app.router.add_get("/api/web/v1/session", self._login_session)
        app.router.add_get("/ui/login/coopdk-login", self._login_page)
        app.router.add_get("/ui/config/config.json", self._login_config)
        app.router.add_post("/api/web/v1/session/auth-redirect", self._login_email)
        app.router.add_get("/ui/login/coopdk-login/mit-id", self._page)
        app.router.add_get("/api/web/v1/Session", self._login_mitid)
        app.router.add_get("/ui/login/coopdk-login/deep-link-confirmation", self._page)
        app.router.add_get("/identity/account/consent", self._login_consent)
        app.router.add_get(LIST_PATH, self._lists)
        app.router.add_get(LIST_PATH + "/{list_id}/items", self._items)
        app.router.add_post(LIST_PATH + "/{list_id}/items/bulk", self._bulk_add)
        app.router.add_put(LIST_PATH + "/{list_id}/items/{item_id}/complete", self._complete)
        app.router.add_put(LIST_PATH + "/{list_id}/items/{item_id}/uncomplete", self._uncomplete)
        # Deleting is something this project never does; the fake refuses it, and the request
        # log shows it if a client ever tried.
        app.router.add_delete(LIST_PATH + "/{list_id}/items/{item_id}", self._refuse)
        app.router.add_get(RECEIPT_PATH + "/list", self._receipt_list)
        app.router.add_get(RECEIPT_PATH + "/{receipt_id}", self._receipt)
        return app

    @web.middleware
    async def _record(self, request: web.Request, handler: Any) -> web.StreamResponse:
        form: dict[str, str] | None = None
        body: Any = None
        if request.content_type == "application/x-www-form-urlencoded":
            form = {k: str(v) for k, v in (await request.post()).items()}
        elif request.content_type == "application/json" and request.can_read_body:
            body = await request.json()
        self.requests.append(
            RecordedRequest(
                request.method,
                request.path,
                dict(request.query),
                dict(request.headers),
                form,
                body,
            )
        )
        if self.fail_with is not None:
            return web.json_response(self.fail_body, status=self.fail_with)
        response: web.StreamResponse = await handler(request)
        return response

    def _authorized(self, request: web.Request) -> bool:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        return not self.reject_bearer and scheme == "Bearer" and token in self._access_tokens

    async def _config(self, request: web.Request) -> web.Response:
        base = str(request.url.origin())
        return web.json_response(
            {
                "data": {
                    "oidc": {
                        "configuration": {
                            "issuer": f"{base}/",
                            "authorizationEndpoint": f"{base}/oauth2/auth",
                            "tokenEndpoint": f"{base}/oauth2/token",
                            "logoutEndpoint": f"{base}/oauth2/sessions/logout",
                        },
                        "client": {"clientId": CLIENT_ID, "redirectUris": [REDIRECT_URI]},
                    },
                    "endpoints": {
                        "shoppingListV2": {
                            "baseUrl": f"{base}/shopping-list/mobile-app",
                            "status": "consolidated",
                            "auth": {
                                "type": "oauth2",
                                "audiences": [f"{base}/shopping-list"],
                                "scopes": ["shopping-list"],
                            },
                        },
                        "feed": {"baseUrl": f"{base}/feed"},
                    },
                }
            }
        )

    async def _authorize(self, request: web.Request) -> web.Response:
        """The login's authorize request: in one step, or page by page with `login_pages`."""
        q = request.query
        if self.login_pages and "consent_verifier" in q:
            return self._authorize_consented(request)
        if self.login_pages and "login_verifier" in q:
            return self._authorize_logged_in(request)
        if (
            q.get("response_type") != "code"
            or q.get("client_id") != CLIENT_ID
            or q.get("redirect_uri") != REDIRECT_URI
            or q.get("code_challenge_method") != "S256"
            or not q.get("code_challenge")
            or len(q.get("state", "")) < 8
        ):
            return web.json_response({"error": "invalid_request"}, status=400)
        if self.login_pages:
            return self._start_login(request)
        code = "fake-code-" + secrets.token_hex(8)
        self._codes[code] = q["code_challenge"]
        target = REDIRECT_URI + "?" + urlencode({"code": code, "scope": SCOPE, "state": q["state"]})
        raise web.HTTPSeeOther(target)

    # The login pages. The real answers set every cookie `Secure`; these leave it out, because
    # the fake serves plain http and aiohttp's client jar does not send a `Secure` cookie over
    # http.

    def _start_login(self, request: web.Request) -> web.Response:
        challenge = "fake-lc-" + secrets.token_hex(8)
        login = FakeLogin(dict(request.query), "fake-csrf-" + secrets.token_hex(8))
        self._logins[challenge] = login
        response = _redirect(request, "/api/web/v1/session", {"login_challenge": challenge})
        _set_login_cookie(response, LOGIN_CSRF_COOKIE, login.csrf, CSRF_LIFETIME)
        return response

    def _authorize_logged_in(self, request: web.Request) -> web.Response:
        verifier = request.query["login_verifier"]
        challenge = self._login_verifiers.get(verifier, "")
        login = self._logins.get(challenge)
        if login is None or request.cookies.get(LOGIN_CSRF_COOKIE) != login.csrf:
            return web.json_response({"error": "invalid_request"}, status=400)
        del self._login_verifiers[verifier]
        login.session = "fake-session-" + secrets.token_hex(8)
        login.consent_csrf = "fake-consent-csrf-" + secrets.token_hex(8)
        self._session_cookie = login.session
        consent_challenge = "fake-cc-" + secrets.token_hex(8)
        self._consent_challenges[consent_challenge] = challenge
        response = _redirect(
            request, "/identity/account/consent", {"consent_challenge": consent_challenge}
        )
        _set_login_cookie(response, SESSION_COOKIE, login.session, SESSION_LIFETIME)
        _set_login_cookie(response, CONSENT_CSRF_COOKIE, login.consent_csrf, CSRF_LIFETIME)
        return response

    def _authorize_consented(self, request: web.Request) -> web.Response:
        verifier = request.query["consent_verifier"]
        login = self._logins.get(self._consent_verifiers.get(verifier, ""))
        cookies = request.cookies
        if (
            login is None
            or cookies.get(LOGIN_CSRF_COOKIE) != login.csrf
            or cookies.get(SESSION_COOKIE) != login.session
            or cookies.get(CONSENT_CSRF_COOKIE) != login.consent_csrf
        ):
            return web.json_response({"error": "invalid_request"}, status=400)
        del self._consent_verifiers[verifier]
        code = "fake-code-" + secrets.token_hex(8)
        self._codes[code] = login.params["code_challenge"]
        query = {"code": code, "scope": SCOPE, "state": login.params["state"]}
        raise web.HTTPSeeOther(REDIRECT_URI + "?" + urlencode(query))

    async def _login_session(self, request: web.Request) -> web.Response:
        challenge = request.query.get("login_challenge", "")
        if challenge not in self._logins:
            return web.json_response({"error": "invalid_request"}, status=400)
        return _redirect(request, "/ui/login/coopdk-login", {"login_challenge": challenge})

    async def _login_page(self, request: web.Request) -> web.Response:
        if self.login_bot_check:
            return web.Response(text=BOT_CHECK_PAGE, content_type="text/html", status=403)
        return await self._page(request)

    async def _page(self, request: web.Request) -> web.Response:
        return web.Response(text=LOGIN_PAGE, content_type="text/html")

    async def _login_config(self, request: web.Request) -> web.Response:
        return web.json_response(
            {"feature": {"memberIdLogin": True}, "validation": {"emailOrPhoneMaxLength": 100}}
        )

    async def _login_email(self, request: web.Request) -> web.Response:
        if self.login_bot_check:
            return web.Response(text=BOT_CHECK_PAGE, content_type="text/html", status=403)
        challenge = request.query.get("login_challenge", "")
        origin = str(request.url.origin())
        if (
            challenge not in self._logins
            or request.content_type != "application/json"
            or request.headers.get("Origin") != origin
            or request.headers.get("X-Requested-With") != WEB_VIEW_APP
            or not _is_email_body(await request.json())
        ):
            return web.json_response({"error": "bad_request"}, status=400)
        if self.login_email_status is not None:
            return web.json_response({"error": "fake"}, status=self.login_email_status)
        if self.login_email_shape is not None:
            return web.json_response(self.login_email_shape)
        browser = f"{origin}/api/web/v1/Session?" + urlencode(
            {"login_challenge": challenge, "metadata": "fake-metadata"}
        )
        mit_id = f"{origin}/ui/login/coopdk-login/mit-id?" + urlencode(
            {
                "redirect_url": MITID_HAND_OFF + "?" + urlencode({"url": browser}),
                "full_name_masked": "T*** P*****",
            }
        )
        return web.json_response({"redirectTo": mit_id})

    async def _login_mitid(self, request: web.Request) -> web.Response:
        """The owner's browser after MitID; the fake skips Signicat and MitID."""
        challenge = request.query.get("login_challenge", "")
        login = self._logins.get(challenge)
        if login is None:
            return web.json_response({"error": "invalid_request"}, status=400)
        verifier = "fake-lv-" + secrets.token_hex(8)
        self._login_verifiers[verifier] = challenge
        origin = str(request.url.origin())
        back = f"{origin}/oauth2/auth?" + urlencode({**login.params, "login_verifier": verifier})
        deep_link = DEEP_LINK + "?" + urlencode({"returnUrl": back})
        return _redirect(
            request, "/ui/login/coopdk-login/deep-link-confirmation", {"redirect_url": deep_link}
        )

    async def _login_consent(self, request: web.Request) -> web.Response:
        challenge = self._consent_challenges.pop(request.query.get("consent_challenge", ""), None)
        login = self._logins.get(challenge or "")
        if login is None:
            return web.json_response({"error": "invalid_request"}, status=400)
        verifier = "fake-cv-" + secrets.token_hex(8)
        self._consent_verifiers[verifier] = str(challenge)
        return _redirect(request, "/oauth2/auth", {**login.params, "consent_verifier": verifier})

    async def _token(self, request: web.Request) -> web.Response:
        if self.token_delay:
            await asyncio.sleep(self.token_delay)
        form = await request.post()
        grant = form.get("grant_type")
        if form.get("client_id") != CLIENT_ID:
            return web.json_response({"error": "invalid_client"}, status=401)
        if grant == "authorization_code":
            challenge = self._codes.pop(str(form.get("code", "")), None)
            verifier = str(form.get("code_verifier", ""))
            if (
                challenge is None
                or form.get("redirect_uri") != REDIRECT_URI
                or challenge_of(verifier) != challenge
            ):
                return web.json_response({"error": "invalid_grant"}, status=400)
            return web.json_response(self._token_answer())
        if grant == "refresh_token":
            if self.refresh_error is not None:
                return web.json_response({"error": self.refresh_error}, status=400)
            token = str(form.get("refresh_token", ""))
            if self._refresh_tokens.get(token, True):
                return web.json_response({"error": "invalid_grant"}, status=400)
            self._refresh_tokens[token] = True
            return web.json_response(self._token_answer())
        return web.json_response({"error": "unsupported_grant_type"}, status=400)

    def _list(self, request: web.Request) -> FakeList:
        try:
            return self.lists[int(request.match_info["list_id"])]
        except KeyError, ValueError:
            raise web.HTTPNotFound() from None

    def _item(self, request: web.Request) -> FakeItem:
        try:
            return self._list(request).items[int(request.match_info["item_id"])]
        except KeyError, ValueError:
            raise web.HTTPNotFound() from None

    async def _lists(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        return web.json_response([lst.to_json() for lst in self.lists.values()])

    async def _items(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        return web.json_response([i.to_json() for i in self._list(request).items.values()])

    async def _bulk_add(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        shopping_list = self._list(request)
        body = await request.json()
        if not isinstance(body, list) or not all(
            isinstance(e, dict) and isinstance(e.get("name"), str) for e in body
        ):
            return web.json_response({}, status=400)
        added = []
        for entry in body:
            self._next_id += 1
            item = FakeItem(self._next_id, entry["name"], int(entry.get("amount", 1)))
            shopping_list.items[item.id] = item
            added.append(item.to_json())
        return web.json_response(added)

    async def _complete(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        item = self._item(request)
        item.state = "Completed"
        return web.json_response(item.to_json())

    async def _uncomplete(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        item = self._item(request)
        item.state = "Normal"
        return web.json_response(item.to_json())

    async def _refuse(self, request: web.Request) -> web.Response:
        return web.json_response({}, status=405)

    async def _receipt_list(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        limit = int(request.query.get("limit", "25"))
        cursor = request.query.get("cursor")
        if cursor is None:
            start = 0
        elif cursor.startswith("page-") and cursor[5:].isdigit():
            start = int(cursor[5:])
        else:
            return web.json_response({}, status=400)
        receipts = [
            {
                "receiptId": r.receipt_id,
                "localPurchaseTimestamp": r.timestamp,
                "storeName": r.store_name,
                "totalAmount": {"value": r.total_value, "currency": "DKK"},
            }
            for r in self.receipts[start : start + limit]
        ]
        body: dict[str, Any] = {"receipts": receipts}
        if self.forced_cursor is not None:
            body["nextCursor"] = self.forced_cursor
        elif start + limit < len(self.receipts):
            body["nextCursor"] = f"page-{start + limit}"
        elif not self.omit_last_cursor:
            body["nextCursor"] = None
        return web.json_response(body)

    async def _receipt(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({}, status=401)
        wanted = request.match_info["receipt_id"]
        for receipt in self.receipts:
            if receipt.receipt_id == wanted:
                response = web.Response(text=receipt.page, content_type="text/html")
                if self.compress_receipts:
                    response.enable_compression()
                return response
        raise web.HTTPNotFound()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the fake Coop on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    fake = FakeCoop()
    print(f"Remote configuration: http://127.0.0.1:{args.port}/appconfig/v1/AppConfiguration")
    web.run_app(fake.app(), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
