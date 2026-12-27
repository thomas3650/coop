# Coop API reference

The Coop app's API as this project knows it: the hosts, the
[remote configuration](domain-language.md#dl-remote-configuration), the login and
the shopping-list calls this project uses. Every entry follows
[`api-standard.md`](api-standard.md). It describes Coop's API, which is Coop's to
change.

Measured claims come from the capture of 2026-12-05,
[`research/2026-12-05-first-capture.md`](research/2026-12-05-first-capture.md), and
the login's capture of 2026-12-16,
[`research/2026-12-16-email-login-capture.md`](research/2026-12-16-email-login-capture.md);
inferred ones from the static read of app 26.12.0,
[`research/2026-10-20-app-26.12.0-static-read.md`](research/2026-10-20-app-26.12.0-static-read.md).

## Hosts and the remote configuration

| Host | What | Status |
|---|---|---|
| `https://api.coopdk.lobyco.net/` | the remote configuration, and the shopping list under `shopping-list/mobile-app/` | measured 2026-12-05 (app 26.12.0) |
| `https://auth.coopdk.lobyco.net/` | the login's issuer: `oauth2/auth`, `oauth2/token`, `oauth2/sessions/logout`; Ory Hydra paths and token formats | measured 2026-12-05 (app 26.12.0) |
| `https://idp.coopdk.lobyco.net/` | the login pages the authorize request sends the web view to | measured 2026-12-05 (app 26.12.0) |
| `coop.app.signicat.com`, `id.signicat.com`, `*.mitid.dk` | MitID, through Signicat, opened from the login page in a browser tab | measured 2026-12-05 (app 26.12.0) |
| `unleash.coopdk.lobyco.net`, `api.omni.coop.dk`, `sstats.coop.dk` | feature flags and analytics | measured 2026-12-05 (app 26.12.0) |

The app fetches the remote configuration first (A-CONFIG-1). The login's client
id, its redirect URI and the shopping list's base URL come from it, not from the
app.

## Headers on every shopping-list call

| Header | Value | Status |
|---|---|---|
| `Authorization` | `Bearer <token>`, the one access token of the login | measured 2026-12-05 (app 26.12.0) |
| `Accept-Language` | the device locale, `da-DK` | measured 2026-12-05 (app 26.12.0) |
| `User-Agent` | the system's `Dalvik/…` agent | measured 2026-12-05 (app 26.12.0) |

No shopping-list call carries a subscription key, `X-ActionName`,
`X-Auth-Compatibility-Mode` or `X-Request-Signature` (measured 2026-12-05, app
26.12.0).

## Errors the app names

Which call answers with which error is not known (inferred from app 26.12.0).

| Area | Names |
|---|---|
| Login and tokens | `access_denied`, `user_blocked`, `invalid_grant`, `token_inactive`; a 403 `insufficient_scope`; `CredentialsPromptRequired` on a 401 or 403, after which the app retries the call |
| Shopping list | too many items, too many lists, too many subscribers, list not found, item not found, operation forbidden, invalid category, sharing link not valid — conditions the app distinguishes; the codes the server sends for them are unknown |

---

## GET appconfig/v1/AppConfiguration

Fetch the remote configuration: the login's endpoints and client, and each service's base URL, key and scopes.

| Auth | Cost | Status |
|---|---|---|
| none | reads only | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| none | | | | |

**200** (real, scrubbed, trimmed):

```jsonc
{
  "data": {
    "oidc": {
      "configuration": {
        "issuer": "https://auth.coopdk.lobyco.net/",
        "authorizationEndpoint": "https://auth.coopdk.lobyco.net/oauth2/auth",
        "tokenEndpoint": "https://auth.coopdk.lobyco.net/oauth2/token",
        "logoutEndpoint": "https://auth.coopdk.lobyco.net/oauth2/sessions/logout"
      },
      "client": { "clientId": "mobile-app", "redirectUris": ["https://mobile-app/auth-redirect"] }
    },
    "endpoints": {
      "shoppingListV2": {
        "baseUrl": "https://api.coopdk.lobyco.net/shopping-list/mobile-app",
        "status": "consolidated",
        "auth": { "type": "oauth2", "audiences": ["https://api.coopdk.lobyco.net/shopping-list"], "scopes": ["shopping-list"] }
      },
      "member-coop": { "baseUrl": "https://member.app.coop.dk/v1.1/members/", "subscriptionKey": "<redacted>" }
      // … one entry per service
    }
    // also freemiumConversion, shopgunConfig, onboardingConfig
  }
}
```

**Cost & mutation** — <a id="a-config-1"></a>A-CONFIG-1: a read with no token
and no key (measured 2026-12-05, app 26.12.0); whether it changes anything on the
server is not known. Who-else-calls: the app, at every start; later starts get a
304 (measured 2026-12-05, app 26.12.0).

**Errors** — none captured.

**Notes** — the request carries `X-ActionName: AppConfiguration`. The services sit
under `data.endpoints`; `shoppingListV2` carries no `subscriptionKey` (measured
2026-12-05, app 26.12.0).

## GET oauth2/auth

Start the login in the app's web view: the OIDC authorization request with PKCE.

| Auth | Cost | Status |
|---|---|---|
| none | part of a login | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| response_type | query | string | yes | `code`; RFC 6749 §4.1.1 |
| scope | query | string | yes | `co2 eventlog shopping-list device-consent offline_access openid legacy-low-security`; OIDC Core §3.1.2.1 needs `openid`, a refresh token needs `offline_access`, the shopping list needs `shopping-list` |
| audience | query | string | yes | space-joined, every audience the app uses; optional to Ory Hydra, but the token carries only the audiences asked for, and the shopping list's is `https://api.coopdk.lobyco.net/shopping-list` |
| client_id | query | string | yes | `mobile-app`; RFC 6749 §4.1.1 |
| redirect_uri | query | string | yes | `https://mobile-app/auth-redirect`; OIDC Core §3.1.2.1 |
| state | query | string | yes | new per login, 8 to 12 characters as the app sends it; Ory Hydra rejects a missing or shorter `state` by default |
| nonce | query | string | no | new per login; optional in the code flow, OIDC Core §3.1.2.1 |
| code_challenge, code_challenge_method | query | string | yes | PKCE, `S256`; the client has no secret, so PKCE is its only proof at the code exchange (RFC 7636); whether Coop's Hydra enforces it is not known |
| hideHeader | query | string | no | `true`; not an OAuth parameter, a flag for Coop's login page |
| app_installation_id | query | string | no | `<uuid>`; not an OAuth parameter; what Coop's login pages use it for is not known |
| adobe_mc | query | string | no | an analytics id; not an OAuth parameter |

**302** — to the login pages, `idp.coopdk.lobyco.net/api/web/v1/session?login_challenge=<redacted>`.
After the login, the web view comes back here and gets a **303** to
`https://mobile-app/auth-redirect?code=<redacted>&scope=…&state=…`, which it
catches (measured 2026-12-05, app 26.12.0).

**Cost & mutation** — <a id="a-auth-1"></a>A-AUTH-1: a login weighs on the
account-lock risk ([R-ACCOUNT-1](requirements.md#r-account-1)). Between the 302
and the 303 the user types an email or phone number, the login page routes them
to MitID through Signicat, and they approve it in the MitID app (measured
2026-12-05, app 26.12.0). Who-else-calls: the app, at a login (measured
2026-12-05, app 26.12.0); and when Coop refuses its refresh, the app sends this
request again from its own HTTP client, not the web view, with `id_token_hint`,
`login_hint` and the `oauth2_authentication_session` cookie, and gets a code with no
page shown and nothing asked of the owner: a silent re-login (measured 2026-12-16,
app 26.12.0, [the silent re-login](research/2026-12-16-email-login-capture.md#the-silent-re-login)).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — the login page's own call is
[`POST api/web/v1/session/auth-redirect`](#post-apiwebv1sessionauth-redirect). The
answers set cookies on this host: `oauth2_authentication_csrf_<n>` (30 minutes) at the
first request, which the return with `login_verifier` must carry; then
`oauth2_authentication_session` (two years) and `oauth2_consent_csrf_<n>` (30
minutes); the consent step's return carries all three (measured 2026-12-16, app
26.12.0). The silent re-login sends `id_token_hint`, the last login's `id_token`, and
`login_hint`, that token's `member_id` claim, and no `prompt`; its `id_token` keeps the
first login's `auth_time` (measured 2026-12-16, app 26.12.0). Logout is
`GET oauth2/sessions/logout` with `post_logout_redirect_uri`, `id_token_hint` and
`app_installation_id`, which expires `oauth2_authentication_session` (measured
2026-12-16, app 26.12.0). The app's start page also offers login by member number; that path was
not captured. MitID opens in a browser tab, not the web view, and the login hands
back to the app twice through addresses the app catches: `https://app.coop.dk/mitid-authentication`
to open MitID, and `coop-member://callback/mitid-result` to finish, whose `returnUrl` is this
request again with a `login_verifier` (measured 2026-12-05, app 26.12.0;
[the steps](research/2026-12-05-first-capture.md#how-the-login-hands-back-from-mitid)). In a desktop
browser the first address lands on the app's download page without its `url`; opening that `url` by hand
goes on to MitID, opening the second address's `returnUrl` in the same browser finishes the login, and the
final redirect, which the browser cannot load, stays in its address bar with the code (measured 2026-12-05,
[the desktop login](research/2026-12-05-desktop-login.md)).

## POST api/web/v1/session/auth-redirect

The login page's email step, on `idp.coopdk.lobyco.net`: the email or phone in, the
next page out.

| Auth | Cost | Status |
|---|---|---|
| none | part of a login | measured 2026-12-16 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| login_challenge | query | string | yes | `<redacted>`, from the authorize request's 302; Ory Hydra's login challenge |
| memberId | body | string | unknown | `null` on a login by email; the login by member number, which may fill it, was not captured |
| emailOrPhone | body | string | yes | `<redacted>`, what the owner typed |
| hasLoginHint | body | boolean | unknown | `false`; never seen otherwise |

**200** (real, scrubbed):

```jsonc
{
  "redirectTo": "https://idp.coopdk.lobyco.net/ui/login/coopdk-login/mit-id?redirect_url=<redacted>&full_name_masked=<redacted>"
}
```

`redirect_url` is `https://app.coop.dk/mitid-authentication?url=…`, and its `url` is
this host's `api/web/v1/Session` with `login_challenge` and `metadata`: the address
the app opens in a browser tab for MitID (measured 2026-12-16, app 26.12.0).

**Cost & mutation** — <a id="a-auth-4"></a>A-AUTH-4: one step of a login, and it
weighs on the account-lock risk like the rest (measured 2026-12-16, app 26.12.0).
What it changes on Coop's side is not known. Who-else-calls: the app's login page,
in its web view, at a login (measured 2026-12-16, app 26.12.0).

**Errors** — none captured.

**Notes** — the web view sends it with `Content-Type: application/json`,
`Accept: application/json, text/plain, */*`, `Origin: https://idp.coopdk.lobyco.net`,
`X-Requested-With: dk.coop.coopplus`, `Sec-Fetch-Site: same-origin`,
`Sec-Fetch-Mode: cors` and `Accept-Language: da-DK`, with no cookie and no
anti-forgery token; the page itself runs no bot check (measured 2026-12-16, app
26.12.0, [the email step](research/2026-12-16-email-login-capture.md#the-email-step)).
Coop's edge in front of this host refuses Home Assistant's client: a Python client
sending the web view's headers got **403** with an Azure block page on the login page and on
`identity/account/consent`, while `api/web/v1/session` answered it as it answers the app
(measured 2026-12-17, [the dev test](research/2026-12-16-email-login-capture.md#the-dev-test-on-2026-12-17)).
The app's own native client passed the consent step in its silent re-login; what the edge reads
is not known. So Home Assistant cannot walk the login's pages and uses the paste-back login.

## POST oauth2/token

Exchange the authorization code for tokens: the end of a login.

| Auth | Cost | Status |
|---|---|---|
| none — no client secret | part of a login | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| grant_type | form | string | yes | `authorization_code`; RFC 6749 §4.1.3 |
| code | form | string | yes | `<redacted>`, from the redirect; RFC 6749 §4.1.3 |
| client_id | form | string | yes | `mobile-app`; RFC 6749 §4.1.3, for a client without a secret |
| code_verifier | form | string | yes | `<redacted>`, the PKCE verifier; RFC 7636 §4.5, because the authorize request sent a challenge |
| redirect_uri | form | string | yes | `https://mobile-app/auth-redirect`; RFC 6749 §4.1.3, because the authorize request sent one |

**200** (real, scrubbed):

```jsonc
{
  "access_token": "<token>",   // opaque, ory_at_…
  "expires_in": 604799,        // seven days
  "id_token": "<JWT>",
  "refresh_token": "<token>",  // opaque, ory_rt_…
  "scope": "co2 eventlog shopping-list device-consent offline_access openid legacy-low-security",
  "token_type": "bearer"
}
```

**Cost & mutation** — <a id="a-auth-2"></a>A-AUTH-2: mints a session's tokens,
one access token for every scope and audience the login asked for (measured
2026-12-05, app 26.12.0). A second session left the phone's app logged in (the
owner's check, 2026-12-05).
No device-binding call followed the login (measured 2026-12-05, app 26.12.0).
Who-else-calls: the app, at a login (measured 2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — none.

## POST oauth2/token

Refresh: trade the [refresh token](domain-language.md#dl-refresh-token) for a new access token.

| Auth | Cost | Status |
|---|---|---|
| none — no client secret | part of a login | measured 2026-12-16 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| grant_type | form | string | yes | `refresh_token`; RFC 6749 §6 |
| refresh_token | form | string | yes | `<token>`; RFC 6749 §6 |
| client_id | form | string | yes | `mobile-app`; RFC 6749 §6, for a client without a secret |

No `scope` is sent (inferred from app 26.12.0).

**200** — none captured.

**Cost & mutation** — <a id="a-auth-3"></a>A-AUTH-3: whether the refresh token
rotates is unknown; [refresh token](domain-language.md#dl-refresh-token) holds how
this project handles that.
Who-else-calls: the app, on a 401 from a service, before retrying the call
(inferred from app 26.12.0); and when it opened eleven days after its login, past
the access token's seven days (measured 2026-12-16, app 26.12.0). Two app starts
within the access token's seven days made no refresh (measured 2026-12-05, app
26.12.0). This project refreshes once a day, which the app has not been seen to do
([D10](decisions.md#d10-refresh-the-login-daily-before-the-refresh-token-expires)).

**Errors** — **400**, when Coop refused the refresh token eleven days after the
login that gave it; the app then logged in again silently, as A-AUTH-1 says
(measured 2026-12-16, app 26.12.0):

```jsonc
{
  "error": "invalid_grant",
  "error_description": "<redacted>"   // ends "The refresh token is malformed or not valid."
}
```

The same `invalid_grant` ended "The refresh token expired." when Home Assistant
refreshed minutes after the access token's seven days (measured 2026-12-24, this
project's own refresh).

The app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — the 200 is taken to be as in A-AUTH-2 (inferred from app 26.12.0).

## GET v1/shopping-lists

List the account's shopping lists.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | reads only | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| none | | | | |

**200** (real, scrubbed, trimmed to one list):

```jsonc
[
  {
    "id": 1234567,                  // integer
    "name": "<list>",
    "permission": "Owner",          // Owner, ReadWrite, Undefined
    "shareType": "Shared",          // Private, Shared, Undefined
    "itemsCount": 3,
    "modifiedDate": "2026-01-15T09:00:00.000Z",
    "createdDate": "2026-01-15T09:00:00.000Z",
    "subscribersCount": 1
  }
]
```

**Cost & mutation** — <a id="a-list-1"></a>A-LIST-1: a read (measured
2026-12-05, app 26.12.0); whether it changes anything on the server is not known.
Who-else-calls: the app, when the list screen opens (measured 2026-12-05, app
26.12.0).

**Errors** — none captured.

**Notes** — the static read's `description` field was not in the answer. `itemsCount` counted only the
open items, and a list shared with the family showed `subscribersCount` 0 (measured 2026-12-05,
[the desktop login](research/2026-12-05-desktop-login.md#the-read)).

## GET v1/shopping-lists/{listId}/items

List a list's items, open and shopped together.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | reads only | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |

**200** (real, scrubbed, trimmed to one item):

```jsonc
[
  {
    "id": 12345678,                 // integer
    "categoryId": 12,               // integer
    "name": "<item>",
    "amount": 1,
    "state": "Normal",              // Normal (open) or Completed (Indkøbte varer)
    "modifiedDate": "2026-01-15T09:00:00.000Z",
    "createdDate": "2026-01-15T09:00:00.000Z",
    "suggestionProductId": "<id>",  // string
    "categoryName": "<category>"
  }
]
```

**Cost & mutation** — <a id="a-list-2"></a>A-LIST-2: a read (measured
2026-12-05, app 26.12.0); whether it changes anything on the server is not known.
Who-else-calls: the app, when a list opens and after each change to it (measured
2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — an item with a unit also carries `unit` {`id`, `fullName`, `order`},
`unitId` and `unitFullName` (measured 2026-12-05, app 26.12.0). Some item carries `offer`, whose shape
is not recorded (measured 2026-12-05, [the desktop login](research/2026-12-05-desktop-login.md#the-read)).

## POST v1/shopping-lists/{listId}/items/bulk

Add one or more items to a list.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | changes the shared list | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |
| (body) | body | array | yes | of new items |
| name | body item | string | yes | the item's text |
| amount | body item | integer | no | `1` for a new item; the app's model lets a free-text item carry only `name` (inferred from app 26.12.0) |
| categoryId | body item | integer | no | the suggestion's category; as for `amount` |
| suggestionId | body item | string | no | sent for an item picked from the suggestions; as for `amount` |

**200** (real, scrubbed): an array of the new items, each shaped as in A-LIST-2, with `state` `Normal`.

**Cost & mutation** — <a id="a-list-3"></a>A-LIST-3: adds the items to the
list (measured 2026-12-05, app 26.12.0).
Who-else-calls: the app, when someone adds an item (measured 2026-12-05, app
26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — the app sends no request signature (measured 2026-12-05, app 26.12.0).

## PUT v1/shopping-lists/{listId}/items/{itemId}/complete

[Mark an item as shopped](domain-language.md#dl-mark-as-shopped): move it to Indkøbte varer.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | changes the shared list | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |
| itemId | path | integer | yes | the item's id |

**200** (real, scrubbed): the item, shaped as in A-LIST-2, with `state` `Completed`.

**Cost & mutation** — <a id="a-list-4"></a>A-LIST-4: sets the item's `state` to
`Completed` (measured 2026-12-05, app 26.12.0). Who-else-calls: the app, when
someone ticks an item (measured 2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — no body (measured 2026-12-05, app 26.12.0).

## PUT v1/shopping-lists/{listId}/items/{itemId}/uncomplete

[Put an item back](domain-language.md#dl-put-back) from Indkøbte varer.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | changes the shared list | inferred from app 26.12.0 |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |
| itemId | path | integer | yes | the item's id |
| restoreItemOrder | query | boolean | unknown | no standard covers it and put-back was not captured; the value the app sends is unknown too |

**Response** — none captured.

**Cost & mutation** — <a id="a-list-5"></a>A-LIST-5: sets the item's `state` to
`Normal` (inferred from app 26.12.0). Who-else-calls: the app, when someone
unticks an item (inferred from app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — no body. The app reads the response as one item, shaped as in
A-LIST-2 (inferred from app 26.12.0). The `Bearer`-only auth is inferred from
the measured A-LIST-4.

## DELETE v1/shopping-lists/{listId}/items/{itemId}

Delete an item. See [decisions](decisions.md) and [R-LIST-6](requirements.md#r-list-6).

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | changes the shared list | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |
| itemId | path | integer | yes | the item's id |

**200** (real):

```jsonc
{}
```

**Cost & mutation** — <a id="a-list-6"></a>A-LIST-6: removes the item from the
list (measured 2026-12-05, app 26.12.0). Who-else-calls: the app, when someone
deletes an item (measured 2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — none.

---

## GET receipt-integration/coopdk/mobile-app/v1/receipt/list

The owner's latest receipts, newest first.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | reads only | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| limit | query | integer | unknown | the app sent `25`; never seen without it |
| cursor | query | string | no | the `nextCursor` of the page before; left out on the first page (measured 2026-12-06, this project's call; the app's use inferred from app 26.12.0) |

The host is `https://api.coopdk.lobyco.net/`. The call carries the headers of every shopping-list call, and the
access token's audience includes `https://api.coopdk.lobyco.net/receipts` (measured 2026-12-05, app 26.12.0).

**200** (real, scrubbed, trimmed to one receipt):

```jsonc
{
  "receipts": [
    {
      "receiptId": "<id>",                                 // string
      "localPurchaseTimestamp": "2026-01-15T09:00:00Z",    // Danish local time despite the Z (Unknown 10)
      "storeName": "<store>",
      "totalAmount": { "value": 123.45, "currency": "DKK" } // a JSON number in kroner
    }
  ],
  "nextCursor": "<cursor>"                                  // present when there are more
}
```

**Cost & mutation** — <a id="a-receipt-1"></a>A-RECEIPT-1: a read (measured 2026-12-05, app 26.12.0); whether it
changes anything on the server is not known. Who-else-calls: the app, when its receipt screen opens (measured
2026-12-05, app 26.12.0).

**Errors** — none captured.

**Notes** — the first page's call carries the query key `limit` alone and no `X-ActionName` header (measured
2026-12-05, app 26.12.0). The app asks for each next page with `limit` 25 and `cursor` set to the page before's
`nextCursor`, and stops when `nextCursor` is null (inferred from app 26.12.0,
[static read](research/2026-12-06-receipt-paging-static-read.md)). Sent that way by this project, four pages in a
row, 2 seconds apart, each answered 200 with the next 25 receipts, older than the page before, and a new
`nextCursor` (measured 2026-12-06, this project's call, not the app's). How the last page ends was not reached
(Unknown 9).

## GET receipt-integration/coopdk/mobile-app/v1/receipt/{receiptId}

One receipt, as an HTML page.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | reads only | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| receiptId | path | string | yes | a `receiptId` from the list |

**200** — `text/html`, never committed ([redaction](api-standard.md#redaction)). Its structure, by element and
class only: `#newReceiptView` holds the app's view — `.paid-total-price` with `.paid-total-price-coin` (the
total, kroner and øre apart), `.tax-label` (VAT), `table.total-info` (discount and bonus rows), and
`table.receipt-table`, whose rows are an item (text and line total), a unit price (`á …`, one cell) or a
`.receipt-table-subitem` discount, each belonging to the item above; `table.payment-info-table` holds the payment.
`#oldReceiptView` holds the printed till receipt as text lines, with the discounts together at the end and the
total after `AT BETALE` (measured 2026-12-05, app 26.12.0).

**Cost & mutation** — <a id="a-receipt-2"></a>A-RECEIPT-2: a read (measured 2026-12-05, app 26.12.0); whether it
changes anything on the server is not known. Who-else-calls: the app, when a receipt is opened, first without
and then with the web view's own headers, followed by the page's stylesheets, scripts and images under
`receipts/static/` (measured 2026-12-05, app 26.12.0).

**Errors** — none captured.

**Notes** — the page carries the member number, the store's address and CVR number, and the transaction and
receipt numbers.

## Other calls in the app

The app's other shopping-list calls are listed in the static read's
[shopping-list calls](research/2026-10-20-app-26.12.0-static-read.md#shopping-list-calls).
Those the capture saw — categories, units, suggestions, auto-complete, member
offers, set an amount, edit an item — are in the capture's
[other calls](research/2026-12-05-first-capture.md#other-calls-seen).

---

## Unknowns

Each is open until a capture answers it; an answered item is deleted.

1. Whether refresh tokens rotate, as the normal session shows it (what a reused
   old one does is not tested).
2. The put-back call's request and response, the `restoreItemOrder` value the app
   sends, and the shape of any error.
3. The refresh token's exact lifetime. It is at most about the access token's seven days: Coop said it had
   expired minutes after them (2026-12-24). A refusal about three days after a login (2026-12-09) gave no
   reason, so it may be shorter. Whether a refresh starts it over, or it counts from the login.
4. Where `app_installation_id` comes from.
5. Which calls the app's widget makes when it polls, and how often.
6. Whether a free-text add sends `suggestionId` or `categoryId`.
7. What the login by member number asks for.
8. What a desktop browser does with the `coop-member://` hand-back link itself, when its `returnUrl`
   is not opened by hand.
9. Whether the receipt list's last page leaves `nextCursor` out or sends null, and how far back the list goes.
10. Whether every receipt's `localPurchaseTimestamp` is Danish local time: one receipt's own face showed the same
    clock time as the field, which ends in `Z`.
