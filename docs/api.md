# Coop API reference

The Coop app's API as this project knows it: the hosts, the
[remote configuration](domain-language.md#dl-remote-configuration), the login and
the shopping-list calls this project uses. Every entry follows
[`api-standard.md`](api-standard.md). It describes Coop's API, which is Coop's to
change.

Measured claims come from the capture of 2026-12-05,
[`research/2026-12-05-first-capture.md`](research/2026-12-05-first-capture.md);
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
| response_type | query | string | unknown | `code` |
| scope | query | string | unknown | `co2 eventlog shopping-list device-consent offline_access openid legacy-low-security` |
| audience | query | string | unknown | space-joined, every audience the app uses, `https://api.coopdk.lobyco.net/shopping-list` among them |
| client_id | query | string | unknown | `mobile-app` |
| redirect_uri | query | string | unknown | `https://mobile-app/auth-redirect` |
| state, nonce | query | string | unknown | new per login |
| code_challenge, code_challenge_method | query | string | unknown | PKCE, `S256` |
| hideHeader | query | string | unknown | `true` |
| app_installation_id | query | string | no | `<uuid>` |
| adobe_mc | query | string | no | an analytics id |

**302** — to the login pages, `idp.coopdk.lobyco.net/api/web/v1/session?login_challenge=<redacted>`.
After the login, the web view comes back here and gets a **303** to
`https://mobile-app/auth-redirect?code=<redacted>&scope=…&state=…`, which it
catches (measured 2026-12-05, app 26.12.0).

**Cost & mutation** — <a id="a-auth-1"></a>A-AUTH-1: a login weighs on the
account-lock risk ([R-ACCOUNT-1](requirements.md#r-account-1)). Between the 302
and the 303 the user types an email or phone number, the login page routes them
to MitID through Signicat, and they approve it in the MitID app (measured
2026-12-05, app 26.12.0). Who-else-calls: the app, at a login (measured
2026-12-05, app 26.12.0); when a refresh fails it reopens the login, apparently
silently with `id_token_hint` (inferred from app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — the login page's own call is `POST api/web/v1/session/auth-redirect`
with `{memberId, emailOrPhone, hasLoginHint}`, answered with `{redirectTo}`, the
next page. The app's start page also offers login by member number; that path was
not captured. MitID opens in a browser tab, not the web view (measured
2026-12-05, app 26.12.0).

## POST oauth2/token

Exchange the authorization code for tokens: the end of a login.

| Auth | Cost | Status |
|---|---|---|
| none — no client secret | part of a login | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| grant_type | form | string | unknown | `authorization_code` |
| code | form | string | unknown | `<redacted>`, from the redirect |
| client_id | form | string | unknown | `mobile-app` |
| code_verifier | form | string | unknown | `<redacted>`, the PKCE verifier |
| redirect_uri | form | string | unknown | `https://mobile-app/auth-redirect` |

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
2026-12-05, app 26.12.0); whether a second session logs the phone out is unknown.
No device-binding call followed the login (measured 2026-12-05, app 26.12.0).
Who-else-calls: the app, at a login (measured 2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — none.

## POST oauth2/token

Refresh: trade the [refresh token](domain-language.md#dl-refresh-token) for a new access token.

| Auth | Cost | Status |
|---|---|---|
| none — no client secret | part of a login | inferred from app 26.12.0 |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| grant_type | form | string | unknown | `refresh_token` |
| refresh_token | form | string | unknown | `<token>` |
| client_id | form | string | unknown | `mobile-app` |

No `scope` is sent (inferred from app 26.12.0).

**Response** — none captured.

**Cost & mutation** — <a id="a-auth-3"></a>A-AUTH-3: whether the refresh token
rotates is unknown; [refresh token](domain-language.md#dl-refresh-token) holds how
this project handles that.
Who-else-calls: the app, on a 401 from a service, before retrying the call
(inferred from app 26.12.0). Two app starts within the access token's seven days
made no refresh (measured 2026-12-05, app 26.12.0).

**Errors** — none captured; the app's own error names are under [Errors the app names](#errors-the-app-names).

**Notes** — the response is as in A-AUTH-2 (inferred from app 26.12.0).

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
    "itemsCount": 0,
    "modifiedDate": "2026-01-15T09:00:00.000Z",
    "createdDate": "2026-01-15T09:00:00.000Z",
    "subscribersCount": 0
  }
]
```

**Cost & mutation** — <a id="a-list-1"></a>A-LIST-1: a read (measured
2026-12-05, app 26.12.0); whether it changes anything on the server is not known.
Who-else-calls: the app, when the list screen opens (measured 2026-12-05, app
26.12.0).

**Errors** — none captured.

**Notes** — the static read's `description` field was not in the answer.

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
`unitId` and `unitFullName` (measured 2026-12-05, app 26.12.0).

## POST v1/shopping-lists/{listId}/items/bulk

Add one or more items to a list.

| Auth | Cost | Status |
|---|---|---|
| `Bearer` | changes the shared list | measured 2026-12-05 (app 26.12.0) |

| Name | In | Type | Required | Notes |
|---|---|---|---|---|
| listId | path | integer | yes | the shared list's id |
| (body) | body | array | yes | of new items |
| name | body item | string | unknown | the item's text |
| amount | body item | integer | unknown | `1` for a new item |
| categoryId | body item | integer | unknown | the suggestion's category |
| suggestionId | body item | string | unknown | sent for an item picked from the suggestions; a free-text add was not captured |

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
| restoreItemOrder | query | boolean | unknown | the value the app sends is unknown |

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

## Other calls in the app

The app's other shopping-list calls are listed in the static read's
[shopping-list calls](research/2026-10-20-app-26.12.0-static-read.md#shopping-list-calls).
Those the capture saw — categories, units, suggestions, auto-complete, member
offers, set an amount, edit an item — and the receipts are in the capture's
[other calls](research/2026-12-05-first-capture.md#other-calls-seen).

---

## Unknowns

Each is open until a capture answers it; an answered item is deleted.

1. Whether refresh tokens rotate, as the normal session shows it (what a reused
   old one does is not tested).
2. Whether a second session logs the phone out.
3. The put-back call's request and response, the `restoreItemOrder` value the app
   sends, and the shape of any error.
4. The refresh token's lifetime.
5. Where `app_installation_id` comes from.
6. Which calls the app's widget makes when it polls, and how often.
7. Whether a free-text add sends `suggestionId` or `categoryId`.
8. What the login by member number asks for.
