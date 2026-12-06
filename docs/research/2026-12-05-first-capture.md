# First capture of the Coop app — 2026-12-05

What three supervised runs of app 26.12.0 showed on the wire. The capture
questions are the
[spec's](../superpowers/specs/2026-10-20-coop-shopping-list-design.md#2-the-capture--the-gono-go-gate);
the endpoint entries this turned measured are in [`api.md`](../api.md).

## The rig

| What | Value |
|---|---|
| Emulator | `coop`, Android 14, `google_apis` arm64, adb root |
| App | `dk.coop.coopplus` 26.12.0, the four split APKs of the [static read](2026-10-20-app-26.12.0-static-read.md#the-apk), same SHA-256; no forced-upgrade prompt |
| Interception | mitmproxy 12.2.3 in WireGuard mode, its CA mounted as a system certificate |
| Frida | not needed: every call the app's own HTTP client made was decrypted |

**The Chrome trap, as it hit here.** The login page runs in the app's web view,
which trusts the system certificate. The MitID step opens in a Chrome tab, and
Chrome rejected the mitmproxy CA (`ERR_CERT_AUTHORITY_INVALID`), so the first two
login attempts stopped in that tab, before MitID was reached. A Chrome command-line flag on the emulator that accepts the mitmproxy CA's
public key fixed it; the third attempt logged in.

## The runs

| Run | What the owner did |
|---|---|
| 1 | Opened the app and logged in, by email and MitID |
| 2 | Opened the app on its stored login, opened the list, added one item and ticked it |
| 3 | Opened the app on its stored login; added an item, changed its amount, edited it, deleted it; opened the receipts and one receipt |

No item was put back in any run.

## Answers

| Question | Answer |
|---|---|
| What the login asks for | Email or phone, then MitID through Signicat, approved in the MitID app. The app's start page also offers login by member number; that path was not taken |
| Client id, redirect URI | `mobile-app`; one redirect URI, `https://mobile-app/auth-redirect`, an https URL the web view catches, not a custom scheme |
| Hosts | Login `auth.coopdk.lobyco.net` (issuer, authorize, token, logout) and `idp.coopdk.lobyco.net` (the login pages); shopping list `api.coopdk.lobyco.net/shopping-list/mobile-app` |
| One token for the shopping list? | Yes. The login asks for every scope and audience at once, the shopping list's among them, and one token answer covers them all |
| Token lifetime | `expires_in` 604799 (seven days) on the access token; the refresh token's lifetime is not in the answer |
| Refresh | None happened: runs 2 and 3 used the stored access token |
| Device binding | No device-binding call during or after the login |
| Shopping-list headers | `Authorization: Bearer` only, beside `Accept-Language` and `User-Agent`; no subscription key, no `X-ActionName`, no `X-Auth-Compatibility-Mode` |
| Remote configuration request | No token and no key; `X-ActionName: AppConfiguration` |
| Ids | List, item and category ids are integers; suggestion and unit ids are strings |
| Items call | Returns open and completed items together, told apart by `state` (`Normal`, `Completed`) |
| Put back | Not captured |
| A second session and the phone | The phone stayed logged in after the emulator's login and all three runs (the owner's check, 2026-12-05) |

## How the login hands back from MitID

Read from run 1's flows on 2026-12-05, by host, path and parameter names only. Three hops between the
app's web view and a Chrome tab:

| Step | Where | What happens |
|---|---|---|
| 1 | Web view | `oauth2/auth` → the login page; the user gives an email or phone number. The page moves to `ui/login/coopdk-login/mit-id`, whose `redirect_url` is `https://app.coop.dk/mitid-authentication?url=…`, with `url` the login page's `api/web/v1/Session` |
| 2 | Chrome tab | The next request is that `api/web/v1/Session`, in Chrome: the app caught the `app.coop.dk` address and opened its `url` in a tab. It goes on to Signicat and MitID |
| 3 | Chrome tab | MitID's web client starts the MitID app's approval and polls until it is approved. The tab then goes back through Signicat to the login page's `signin-signicat-mitid`, and lands on `ui/login/coopdk-login/deep-link-confirmation`, whose `redirect_url` is `coop-member://callback/mitid-result?returnUrl=…`. `returnUrl` is `oauth2/auth` with the login's own parameters plus a `login_verifier` |
| 4 | Web view | The next request is that `returnUrl`, in the web view: the app caught `coop-member://`. Hydra answers with the consent step, then the **303** to `https://mobile-app/auth-redirect?code=<redacted>` |

The login started in the web view and finished there; only MitID ran in the Chrome tab. The approval
happened on another device: the tab showed a QR code, the owner scanned it with the MitID app on their phone
and approved there, while the tab polled (the owner's account, 2026-12-05).

## Other calls seen

Not in [`api.md`](../api.md), which holds only what this project uses.

| Area | Calls |
|---|---|
| Receipts | `GET receipt-integration/coopdk/mobile-app/v1/receipt/list?limit=25` → `{receipts: [{receiptId, localPurchaseTimestamp, storeName, totalAmount: {value, currency}}], nextCursor}`; `GET …/v1/receipt/{receiptId}` → an HTML page, not JSON. Both `Bearer`, audience `https://api.coopdk.lobyco.net/receipts` |
| Shopping list, read-only | `categories`, `units`, `shopping-lists/member-offer-items`, `…/{listId}/popular-suggestions?top=15`, `…/{listId}/auto-complete?top=5&query=` |
| Member | `member.app.coop.dk/v1.1/members/…` (scheme, accounts, cards, store, e-money), with a subscription key from the remote configuration |
| Recipes | Configured, not called: `recipe.app.coop.dk/v1/` and `/v2/` with subscription keys, and `api.coopdk.lobyco.net/recipe-integration/mobile-app` with `Bearer` |
| Analytics | `sstats.coop.dk`, `api.omni.coop.dk`, `unleash.coopdk.lobyco.net`, `admin.coopdk.lobyco.net/eventlog-api` |

## The scrubber on these flows

A pattern scan of the export for JWTs, bearer tokens and emails found none
unmasked; the files were not read one by one, and the receipt HTML was not
checked. It also
masked values that are not private, which hides the shape: an item's `state`, a
unit's name, category names. The committed examples in [`api.md`](../api.md)
are written from the raw shapes with the standard's placeholders.

## Verdict

**Stop for the owner** — the spec's first stop condition holds: the login needs
the phone, for MitID's approval in the MitID app. The shopping-list API itself is
a go: one `Bearer` token, plain JSON, no signature, no key, every call this
project needs measured except put-back. The second session did not log the phone
out.
