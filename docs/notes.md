# Notes

The inbox. What a session learns, and what the owner says that must outlive a session, goes here at
once, until it settles and moves to its home ([way-of-working §4](way-of-working.md#4-docs), *Notes
are the inbox*). Agent auto-memory is off, so this file is the memory. It also keeps the dates to
renew, which stay.

## Dates to renew

Things that expire. Update the row when you renew.

| What | Expires | How to renew |
| --- | --- | --- |
| Interaction limit (collaborators only) | 2027-06-02 | `gh api -X PUT repos/thomas3650/coop/interaction-limits -f limit=collaborators_only -f expiry=six_months`; check with `gh api repos/thomas3650/coop/interaction-limits` |

## Entries

Format: a dated bullet, one or two lines, with the source where there is one. Mark what the owner
said with **(owner)**: it outweighs what a session found out.

- 2026-10-20 **(owner)**: The agent handles GitHub — the repo, its settings, issues, PRs and merging when ready — without asking each time.
- 2026-10-20 **(owner)**: The owner approves each spec.
- 2026-10-20 **(owner)**: The agent asks the owner to approve each plan before it is executed.
- 2026-10-20 **(owner)**: Implementation goes to subagents by default; a small task is done natively.
- 2026-12-05 **(owner)**: The first thing to build is the Coop login working: the one-time browser login, the code exchange and the refresh ([#25](https://github.com/thomas3650/coop/issues/25)), before Home Assistant and the MCP server.
- 2026-12-05 **(owner)**: MVP first: try the real endpoint with an untested spike before building; once it works, add the tests and refine the code. Saves building what does not work ([#25](https://github.com/thomas3650/coop/issues/25)).
- 2026-12-05: In a desktop browser, Coop's login page moves on after the email to `https://app.coop.dk/mitid-authentication?url=…`, which lands on `https://medlem.coop.dk/coop-app/?cid=deeplink`, the app's download page, and drops `url`; the desktop login stops there unless that `url` is opened by hand ([#25](https://github.com/thomas3650/coop/issues/25), the spike's first run).
- 2026-12-05: The spike's real login from a desktop browser worked: the code exchange gave an access, a refresh and an id token with the app's full scope ([the desktop login](research/2026-12-05-desktop-login.md)). A live read of the shared list with those tokens worked too. Not tried yet: a live refresh, which needs the owner's yes. The owner has not yet checked that the phone stayed logged in.
- 2026-12-05 **(owner)**: Version 1 is the MCP server only, on a Coop client that does the work; Home Assistant entities come later on the same client. Every read calls Coop: no caching, except a parsed receipt, which never changes. No cap on calls for now; several items are added in one call. Receipts are in.
- 2026-12-05 **(owner)**: The agent takes version 1 from the specs to a PR ready to try in a dev Home Assistant without stopping for each approval; the owner then tests it there. Requests to the real Coop still need a fresh yes.
- 2026-12-05 **(owner)**: Every unit test uses a mock of Coop; only manual tests use the real Coop.
- 2026-12-05 **(owner)**, dev Home Assistant review of the setup, page 1 ("Connect to Coop"): drop the configuration address field; the remote configuration's address is a constant in the code, not something the owner gives.
- 2026-12-05 **(owner)**, dev Home Assistant review, page 2 ("Log in to Coop"): the login link must open in a new tab. In the app's browser pane it opened in the same tab, which left Home Assistant and lost the setup dialog; Home Assistant already renders it with `target="_blank"`, so the pane ignores that, and a normal browser opens a new tab.
- 2026-12-05, dev Home Assistant review, page 3 (Coop's login page, in the owner's Chrome): after the email the browser did not reach MitID; it ended at `https://medlem.coop.dk/coop-app/?cid=deeplink`, the app's download page, which carries nothing to paste. The address the owner could have pasted is the login page's own `ui/login/coopdk-login/mit-id?redirect_url=…`, before its button is pressed; the setup's text does not say so.
- 2026-12-05, dev Home Assistant run in Chrome: pasting the login page's `mit-id?redirect_url=…` address into the setup, before pressing its "Fortsæt", gave the next address, and opening it reached MitID (Signicat). MitID's page then asks for the MitID user id, which only the owner enters.
- 2026-12-05, dev Home Assistant run in Chrome, the end: after MitID the tab landed on `deep-link-confirmation`; pasting its address gave the last link, which ended at `https://mobile-app/auth-redirect?code=…`. The owner copied that from the address bar and pasted it; the entry was created. The real login works through the setup, with three pastes: the MitID page before its "Fortsæt", the deep-link confirmation, and the final address.
- 2026-12-05, dev Home Assistant on the real Coop, through the MCP server on the owner's yes: every read worked (the list, the latest 25 receipts, one receipt parsed with its sums agreeing and no private field in the answer). On the owner's yes, one test item "MCP test" was added, marked as shopped and put back: all three worked, so put back without `restoreItemOrder` is accepted (Unknown 2's request shape, from this project's call, not the app's). The item is left on the list for the owner to delete in the app.
- 2026-12-05, dev Home Assistant review, the MCP token page: its text held `<token>`, which the frontend read as an unclosed tag and showed "Translation error: UNCLOSED_TAG" instead of the token. Fixed, with a test.
- 2026-12-05 **(owner)**: The MCP token stays a manual step: created from the integration's options, shown once, only its SHA-256 kept. The Coop tokens stay in the config entry, as every integration keeps its logins; Home Assistant offers no encrypted store, and a key on the same disk would add nothing.
- 2026-12-06, dev Home Assistant on the real Coop, version 0.2.0, on the owner's yes (not installed on the real Home Assistant): the to-do entity showed the shared list in the To-do lists dashboard; adding a test item, ticking it and unticking it through the card reached Coop; a rename was refused with nothing sent; the edit dialog and the completed section offered no delete; the refresh button made one read; an MCP mark-as-shopped and put-back showed on the entity at once. Not tried on the real list: a delete through Home Assistant's own services (covered offline), Assist (no conversation agent in the dev configuration). The test item stays on the list for the owner to delete in the app.
- 2026-12-06, dev Home Assistant on the real Coop, receipts in Home Assistant, on the owner's yes with the real Home Assistant's integration stopped: setup in Chrome needed no MitID (Chrome still held a Coop login) and went straight to the final address. The Last receipt sensor showed a parsed receipt with its lines; the get receipts action answered the latest 25, a walk since a date (two pages, 2 seconds apart, complete), and a receipt found on the walk's second page with its lines; a date with a receipt id was refused; the refresh button read both. No errors in the log. The Coop entry was removed from the dev Home Assistant afterwards.
- 2026-12-11 **(owner)** ([#46](https://github.com/thomas3650/coop/issues/46)): Two real Coop receipts failed the exact line-sum check by `-0.02 kr` and `-0.04 kr` because Coop's app view emitted an extra `-0.01 kr` per unit discount subitem on a discounted item with bottle deposit, absent from the printed till receipt and the header discount total. Tolerate line-sum mismatches up to 1.00 kr when the till total still agrees, returning the parsed lines with a `warning` field so any discrepancy is easy to spot in the JSON.
