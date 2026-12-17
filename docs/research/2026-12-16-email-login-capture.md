# The email step and the silent re-login — 2026-12-16

What one supervised run of app 26.12.0 showed on the wire: the login's email step (capture 1 of the
[login-flow spec](../superpowers/specs/2026-12-16-login-flow.md#the-captures)) and, before it, the app's own
recovery from a refused refresh, which the spec planned as capture 2. The endpoint entries are in
[`api.md`](../api.md).

## The run

The rig is the [first capture's](2026-12-05-first-capture.md#the-rig), on the same emulator and the same app
install, logged in since 2026-12-05. Home Assistant's integration was loaded on the owner's real Home Assistant
but logged out, waiting for a re-login, so it sent nothing to Coop; the owner left it so (owner, 2026-12-16).

| Step | What the owner did |
|---|---|
| 1 | Opened the app, eleven days after its last login |
| 2 | Opened the payment card's "Godkend telefon" page by mistake, typed a password there and stopped at MitID |
| 3 | Logged out under Profil, then logged in by email and MitID, approved on the phone |

Step 2 went to a separate login, `accounts.cl.coop.dk`, for the device binding. Its MitID step was not
approved, and the binding answered `status=failed`, so the phone was not bound. It is not part of this project.

## Answers

| Question | Answer |
|---|---|
| Bot check or CAPTCHA on the email step | None. Every host the app and the browser tab reached during the login was listed: Coop's, Signicat's, MitID's, the app's analytics and other services, and Chrome's own Google calls. None of them is a bot-check service. The login page's configuration has no captcha flag |
| Anti-forgery token on the email step | None. The email call sends no cookie, no token header, only the `login_challenge` in its query |
| Cookies the login page sets | None the web view keeps. The login page's own cookies are set in the browser tab, during MitID, and stay there |
| Cookies the authorize host sets | `oauth2_authentication_csrf_<n>`, 30 minutes, at the first authorize request; `oauth2_authentication_session`, two years, and `oauth2_consent_csrf_<n>`, 30 minutes, when the `login_verifier` comes back. A plain cookie jar sends what the app sends |
| The MitID link | In the email call's answer: the login page's `mit-id` page, whose `redirect_url` wraps the address the browser tab opens, `api/web/v1/Session` with `login_challenge` and `metadata` |
| The pasted address | Unchanged since 2026-12-05: `deep-link-confirmation`, whose `redirect_url` is `coop-member://callback/mitid-result`, whose `returnUrl` is the login's own authorize request plus a `login_verifier` |
| How the app stays logged in | It refreshed when it opened, Coop refused the refresh, and the app logged in again silently, with no page shown and nothing asked of the owner |

## The email step

Run 3's login, by host, path, the names of parameters and cookies, and the values that are not secret.
The web view sends `X-Requested-With: dk.coop.coopplus` on every request, and `Accept-Language: da-DK` on page
loads and the email call; the page's own fetch of `ui/config/config.json` sends
`da-DK,da;q=0.9,en-US;q=0.8,en;q=0.7`. Its user agent is Android's web view, `…; wv) … Chrome/113…`. The code
exchange, from the app's own HTTP client, sends no cookie.

| # | Who | Request | Answer |
|---|---|---|---|
| 1 | Web view | `GET auth…/oauth2/auth`, the app's parameters as on 2026-12-05; no cookie | 302 to `idp…/api/web/v1/session?login_challenge`; sets `oauth2_authentication_csrf_<n>` (`Max-Age=1800`, `HttpOnly`, `Secure`, `SameSite=None`) |
| 2 | Web view | `GET idp…/api/web/v1/session?login_challenge` | 302 to `idp…/ui/login/coopdk-login?login_challenge` |
| 3 | Web view | The login page and its `ui/config/config.json` | 200 |
| 4 | Web view | `POST idp…/api/web/v1/session/auth-redirect?login_challenge`, `Content-Type: application/json`, `Accept: application/json, text/plain, */*`, `Origin: https://idp.coopdk.lobyco.net`, `Sec-Fetch-Site: same-origin`, `Sec-Fetch-Mode: cors`; body `{memberId: null, emailOrPhone, hasLoginHint: false}`; no cookie | 200, `{redirectTo}`: `idp…/ui/login/coopdk-login/mit-id?redirect_url=…&full_name_masked=…` |
| 5 | Web view | That `mit-id` page | 200; it shows the masked name and a button |
| 6 | Browser tab | `GET idp…/api/web/v1/Session?login_challenge&metadata` | 302 to Signicat, then MitID; the owner approves on the phone |
| 7 | Browser tab | Back through Signicat to `idp…/signin-signicat-mitid`, then `…/external-provider-callback-signicat-mit-id` | Lands on `ui/login/coopdk-login/deep-link-confirmation?redirect_url` |
| 8 | Web view | `GET auth…/oauth2/auth` with the login's parameters and `login_verifier`; cookie `oauth2_authentication_csrf_<n>` | 302 to `idp…/identity/account/consent?consent_challenge`; sets `oauth2_authentication_session` (`Max-Age=63072000`) and `oauth2_consent_csrf_<n>` (`Max-Age=1800`) |
| 9 | Web view | `GET idp…/identity/account/consent?consent_challenge`; no cookie | 302 back to `auth…/oauth2/auth` with `consent_verifier` |
| 10 | Web view | `GET auth…/oauth2/auth` with `consent_verifier`; cookies `oauth2_authentication_csrf_<n>`, `oauth2_authentication_session`, `oauth2_consent_csrf_<n>` | 303 to `https://mobile-app/auth-redirect?code&scope&state` |
| 11 | App | `POST auth…/oauth2/token`, the code exchange | 200: `access_token`, `expires_in`, `id_token`, `refresh_token`, `scope`, `token_type` |

- The headers, in the order the web view sent them (`Cookie` left out; the user agent written out once above):

  | Hops | Headers, in order |
  |---|---|
  | 1, 2, 3's page, 8, 9, 10 (page loads) | `Upgrade-Insecure-Requests: 1`, `User-Agent`, `Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7`, `Accept-Language: da-DK`, `X-Requested-With: dk.coop.coopplus`, `Sec-Fetch-Site: none`, `Sec-Fetch-Mode: navigate`, `Sec-Fetch-User: ?1`, `Sec-Fetch-Dest: document`, `Accept-Encoding: gzip, deflate` |
  | 3's `config.json` | `User-Agent`, `Accept: */*`, `X-Requested-With`, `Sec-Fetch-Site: same-origin`, `Sec-Fetch-Mode: cors`, `Sec-Fetch-Dest: empty`, `Accept-Encoding: gzip, deflate`, `Accept-Language: da-DK,da;q=0.9,en-US;q=0.8,en;q=0.7`, then `If-None-Match` and `If-Modified-Since`, as the page had loaded it before |
  | 4 (the email call) | `Content-Length`, `Accept: application/json, text/plain, */*`, `Accept-Language: da-DK`, `User-Agent`, `Content-Type: application/json`, `Origin`, `X-Requested-With`, `Sec-Fetch-Site: same-origin`, `Sec-Fetch-Mode: cors`, `Sec-Fetch-Dest: empty`, `Accept-Encoding: gzip, deflate`; no `Referer` |

- The authorize request of step 1 carried `response_type`, `scope`, `audience`, `client_id`, `redirect_uri`,
  `state`, `nonce`, `code_challenge`, `code_challenge_method` (`S256`), `app_installation_id`, `hideHeader` and
  `adobe_mc`.
- The `metadata` of step 6 and the `full_name_masked` of step 4 were not read.
- From step 1 to step 8, the `oauth2_authentication_csrf_<n>` cookie must still be alive: the owner has 30
  minutes from the start of a login to its return.

## The silent re-login

Run 1, when the app opened. Every request is from the app's own HTTP client (user agent `Dalvik/2.1.0 …`), not
the web view, and no page was shown.

| # | Request | Answer |
|---|---|---|
| 1 | `POST auth…/oauth2/token`, the refresh | **400**, `{error: "invalid_grant", error_description}`; the description ends "The refresh token is malformed or not valid." |
| 2 | `GET auth…/oauth2/auth` with `response_type`, `scope`, `audience`, `client_id`, `redirect_uri`, a new `state`, `nonce` and `code_challenge` (`S256`), `id_token_hint`, `app_installation_id`, `hideHeader`, `login_hint`; cookie `oauth2_authentication_session`; no `prompt` | 302 to `idp…/api/web/v1/session?login_challenge`; sets `oauth2_authentication_csrf_<n>` |
| 3 | `GET idp…/api/web/v1/session?login_challenge`; no cookie | 302 straight back to `auth…/oauth2/auth` with `login_verifier`: no login page |
| 4 | That `oauth2/auth`; cookies `oauth2_authentication_session`, `oauth2_authentication_csrf_<n>` | 302 to `idp…/identity/account/consent?consent_challenge`, then 302 back with `consent_verifier` |
| 5 | `oauth2/auth` with `consent_verifier`; the three cookies | 303 to `https://mobile-app/auth-redirect?code` |
| 6 | `POST auth…/oauth2/token`, the code exchange | 200, as in the email step |

- `id_token_hint` is the `id_token` of the last login; `login_hint` equals its `member_id` claim.
- The new `id_token`'s `auth_time` is the 2026-12-05 login: Coop counts the silent re-login as the same
  authentication.
- The app's last login was on 2026-12-05, eleven days earlier. Whether Coop refused the refresh token for its age
  or for another reason is not known.
- Logout (run 3) sends `GET auth…/oauth2/sessions/logout` with `post_logout_redirect_uri`, `id_token_hint` and
  `app_installation_id`, by way of `idp…/api/web/v1/session/logout`. It expires `oauth2_authentication_session`.

## What this means for the login-flow spec

- **Capture 1's stop condition does not hold**: no bot check, no anti-forgery token. The email login can be
  built as the spec describes, with the cookies a plain jar keeps.
- **What the spec planned as capture 2 happened here**: a refused refresh, then a silent re-login the owner was
  not asked for. The app sends it from its own HTTP client, not its web view; it needs the
  `oauth2_authentication_session` cookie from the last login and that login's `id_token`.
- Whether this replaces capture 2 is the owner's call.

## The scrubber on these flows

The export's 677 files were scanned for the login's new fields: `emailOrPhone`, `full_name_masked`,
`login_hint` and `id_token_hint` were masked wherever they appeared, and no email address was found. The files
were not read one by one.

## The dev test on 2026-12-17

Version 0.4.0's email login, run from a dev Home Assistant (Python's aiohttp, sending the web view's
user agent and headers in the captured order) on the owner's yes:

| Hop | From | Answer |
|---|---|---|
| `GET auth…/oauth2/auth` | Home Assistant | 302 to `idp…/api/web/v1/session`, as captured |
| `GET idp…/api/web/v1/session` | Home Assistant | 302 to the login page, as captured |
| `GET idp…/ui/login/coopdk-login` | Home Assistant | **403**, 1484 bytes of HTML titled "Service unavailable", an `x-azure-ref` header, in about 10 ms; the same with `Accept-Encoding` set to the captured `gzip, deflate` |
| The login page, the email, MitID | The owner's Chrome | As captured |
| `GET auth…/oauth2/auth` with `login_verifier` | Home Assistant | 302 to `idp…/identity/account/consent`, as captured |
| `GET idp…/identity/account/consent` | Home Assistant | **403**, the same block page |

In the app's silent re-login the app's own native client (user agent `Dalvik/2.1.0 …`,
`Accept-Encoding: gzip`) sends the same consent hop and gets 302. So the edge tells clients apart,
not paths alone; what it reads (the user agent against the connection's own fingerprint, or
something else) is not known. Making Home Assistant pass as another client to get through was not
tried: it would mean getting past Coop's bot protection.

What follows: Home Assistant cannot walk the login's pages, so the email login is removed and
the silent re-login is not built, and Home Assistant keeps the paste-back login, whose pages the owner's
browser loads. Run the same day, the paste-back login worked from the dev Home Assistant.
