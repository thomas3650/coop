# The Coop login from a desktop browser — 2026-12-05

What the Plan 2A spike showed when it ran the real login outside the app: a desktop browser for the login
pages, the MitID app on the owner's phone for the approval. Host and path only; no values. The steps on the
phone are in [the first capture](2026-12-05-first-capture.md#how-the-login-hands-back-from-mitid).

## What was sent

Only what the app sent in the first capture, in the same order:

| Request | From | What |
|---|---|---|
| `GET appconfig/v1/AppConfiguration` | the spike | `X-ActionName: AppConfiguration`; the answer's authorize and token endpoints, client id and redirect URI matched the capture |
| `GET oauth2/auth` | the browser | the app's scope and audiences, S256 PKCE, a new `state`, `nonce` and installation id, `hideHeader=true` |
| the login pages, Signicat and MitID | the browser | whatever those pages load |
| `POST oauth2/token` | the spike | `authorization_code`, with the code, `client_id`, the PKCE verifier and `redirect_uri` |

## The runs

| Run | What happened |
|---|---|
| 1, first try | After the email, the login page went to `app.coop.dk/mitid-authentication`, which landed on `medlem.coop.dk/coop-app/`, the app's download page, without its `url`. Stopped there |
| 1, second try | In the app's browser pane. At `ui/login/coopdk-login/mit-id`, its `redirect_url`'s `url` (the login page's `api/web/v1/Session`) was opened by hand: Signicat and MitID followed, with a QR code the owner scanned and approved on their phone. The tab landed on `ui/login/coopdk-login/deep-link-confirmation`; its `coop-member://` link's `returnUrl` was opened by hand in the same tab, and ended at `https://mobile-app/auth-redirect` with `code` and `state`. That page does not load, and the code was never exchanged, so this try made no session |
| 2 | The owner pasted the login link into the browser and went through it alone, ending at `https://mobile-app/auth-redirect` with `code`, `scope` and `state`; `state` matched. Which hand-back addresses needed opening by hand in this run was not recorded. The owner copied the address from the address bar, and the spike exchanged the code at once |

## Answers

| Question | Answer |
|---|---|
| Does the login finish outside the app? | Yes. Run 2's code exchange answered 200 with `access_token`, `refresh_token`, `id_token`, `expires_in`, `scope` and `token_type` |
| Scope granted | `co2 eventlog shopping-list device-consent offline_access openid legacy-low-security`, the app's full set |
| Access token lifetime | Seven days, as in the capture |
| The first hand-back on a desktop | `app.coop.dk/mitid-authentication` drops its `url` and lands on the app's download page; opening that `url` by hand goes on to MitID |
| The second hand-back on a desktop | Opening the `coop-member://` link's `returnUrl` in the same browser finishes the login. What the browser does with the `coop-member://` link itself was not tried |
| The final address | `https://mobile-app/auth-redirect` does not load in a desktop browser, but the address bar keeps it, `code` included; the owner copies it from there |
| MitID | A QR code, scanned and approved with the MitID app on the owner's phone, as in the capture |
| The phone's app | Not checked yet |

## The read

With run 2's access token, on the owner's yes, the spike made the two reads the app makes when the list
opens, with the shopping-list headers of [`api.md`](../api.md#headers-on-every-shopping-list-call) and no
refresh:

| Request | Answer |
|---|---|
| `GET v1/shopping-lists` | 200: one list, `shareType` `Shared`, `permission` `Owner`, `itemsCount` and `subscribersCount` 0 |
| `GET v1/shopping-lists/{listId}/items` | 200: the open (`Normal`) and shopped (`Completed`) items together; fields `amount`, `categoryId`, `categoryName`, `createdDate`, `id`, `modifiedDate`, `name`, `offer`, `state`, `suggestionProductId` |

`itemsCount` equalled the number of open items, not of all items. `subscribersCount` was 0 on a list shared with the family. Some
item carried `offer`, a field the first capture did not show.

## Verdict

**Go.** A person can log in from a desktop browser and MitID on their phone, if the setup tells them which
address to copy back at each stop, and the tokens read the shared list. Not tried yet: a refresh.
