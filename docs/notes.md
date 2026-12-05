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
