# Decisions

Lasting decisions, newest last. Each entry is short and points to where the reasoning is. Entries
aren't edited, except to set their status to `superseded by D<n>`.

Format:

```markdown
### D<n>: <title>
- **Date:** YYYY-MM-DD · **Status:** active | superseded by D<m>
- **Decision:** one or two sentences.
- **Why:** one or two sentences.
- **Source:** link to the issue, spec (and section) or PR.
```

### D1: Never delete items or clear Indkøbte varer
- **Date:** 2026-10-20 · **Status:** active
- **Decision:** Home Assistant never deletes an item from the shared list and never clears Indkøbte varer.
- **Why:** Nothing the family wrote may be lost from the dashboard; marking as shopped is the only way out.
- **Source:** [R-LIST-6](requirements.md#r-list-6)

### D2: Phase 1 list scope
- **Date:** 2026-10-20 · **Status:** active
- **Decision:** In phase 1, adding an item uses free text with quantity 1 and no product search, items are not renamed, and only the one shared list is shown.
- **Why:** Keeps phase 1 focused on the owner's household dashboard needs without catalogue or multi-list complexity.
- **Source:** [2026-10-20 spec — Goals](superpowers/specs/2026-10-20-coop-shopping-list-design.md#goals), [integration section](superpowers/specs/2026-10-20-coop-shopping-list-design.md#4-the-home-assistant-integration), and [Not in this phase](superpowers/specs/2026-10-20-coop-shopping-list-design.md#not-in-this-phase)

### D3: One public repo for client and integration
- **Date:** 2026-10-20 · **Status:** active
- **Decision:** Both the Coop API client and the Home Assistant integration live in one public repository from the first commit, with the client bundled into the integration at release.
- **Why:** One repo keeps the client and integration aligned without cross-repo release coordination while still letting the integration install cleanly through HACS.
- **Source:** [R-REPO-1](requirements.md#r-repo-1)

### D4: Personal HACS install only
- **Date:** 2026-10-20 · **Status:** active
- **Decision:** No listing in HACS's default store, and no support for other Coop members.
- **Why:** Phase 1 is built solely for the owner's own Home Assistant with the owner's own Coop login.
- **Source:** [2026-10-20 spec — Not in this phase](superpowers/specs/2026-10-20-coop-shopping-list-design.md#not-in-this-phase)

### D5: Antigravity-only agent configuration
- **Date:** 2026-12-02 · **Status:** active
- **Decision:** This repo uses Antigravity (`AGENTS.md` and `.agents/`) without maintaining parallel Claude Code configuration (`CLAUDE.md`, `.claude/`). The agent pre-tool guard allows reading `.captures/`, `captures/`, `local/`, and `decompiled/` (for scrubbed captures and decompiled app sources), and delegates blocking pushes to `main` to GitHub branch protection rather than the agent hook.
- **Why:** Maintaining parallel Claude Code configuration adds duplication for a tool not used here; agents need to read scrubbed captures and decompiled sources while `.gitignore` and repo-hygiene tests keep them out of git; GitHub branch protection enforces `main` push restrictions reliably across every client.
- **Source:** [2026-12-02 hub review alignment spec](superpowers/specs/2026-12-02-hub-review-alignment-design.md)
- Differs from the hub: P-SEC-6 (as of hub practice dated 2026-11-21)
- Differs from the hub: P-DOCS-1 (as of hub practice dated 2026-11-21)
- Differs from the hub: P-WOW-4 (as of hub practice dated 2026-11-21)
- Differs from the hub: P-AGENT-1 (as of hub practice dated 2026-11-21)
- Differs from the hub: P-AGENT-2 (as of hub practice dated 2026-11-21)

### D6: Keep custom HACS release pipeline
- **Date:** 2026-12-02 · **Status:** active
- **Decision:** Keep the repo's custom HACS release check and zip release pipeline instead of adopting `release-please`.
- **Why:** The existing workflow validates release PR titles, manifest version bumps, and changelog entries, and builds the HACS integration archive with the bundled Coop API client without migrating to a second release tool.
- **Source:** [2026-12-02 hub review alignment spec](superpowers/specs/2026-12-02-hub-review-alignment-design.md) and [`releasing.md`](releasing.md)
- Differs from the hub: P-CI-11 (as of hub practice dated 2026-11-16)
- Differs from the hub: P-CI-12 (as of hub practice dated 2026-11-16)

### D7: One integration holds the Coop session and the MCP server
- **Date:** 2026-12-05 · **Status:** active
- **Decision:** The Home Assistant custom integration owns the Coop session and an MCP endpoint on Home Assistant's own HTTP server, behind a token of its own that reaches only the Coop tools. Version 1 is the MCP endpoint alone; the to-do entity and the refresh button come later in the same integration. No HA App, and no registration with Home Assistant's built-in MCP Server.
- **Why:** Agents are the main use case, and Claude's cloud connectors need a public HTTPS address that the owner's Home Assistant already has; an App would need a second way in and twice the parts, and Home Assistant's built-in MCP Server serves an integration's tools only to admin users, whose token controls the whole house.
- **Source:** [#27](https://github.com/thomas3650/coop/issues/27), [the 2026-12-05 spec](superpowers/specs/2026-12-05-home-assistant-and-mcp-server.md)

### D8: Receipts read through the MCP server
- **Date:** 2026-12-05 · **Status:** active; widened by [D9](#d9-receipts-in-home-assistant-paged-back-to-a-date)
- **Decision:** Agents read the owner's latest 25 receipts and one receipt's parsed lines through two MCP tools. Read only; the app's view of the page is parsed, the sums must agree or the receipt is unparsed; the member number, transaction numbers, payment and address are dropped; a parsed receipt is cached because it never changes.
- **Why:** The owner wants agents to answer what was bought and what it cost; the latest 25 are all the app's captured call gives without a guessed request.
- **Source:** [the receipts spec](superpowers/specs/2026-12-05-receipts.md), [R-RECEIPT-1](requirements.md#r-receipt-1)

### D9: Receipts in Home Assistant, paged back to a date
- **Date:** 2026-12-06 · **Status:** active
- **Decision:** The receipt list is read back to a date by sending each page's cursor, as the app does, 2 seconds apart and at most 10 pages; a walk never reads a receipt's page. Home Assistant gets a Last receipt sensor, read every 3 hours and on the refresh button, and an action that answers on request. A receipt's lines never enter Home Assistant's history. Matching a receipt against the shared list is the assistant's job, not the integration's.
- **Why:** The owner wants receipts where scripts, dashboards and Assist can use them. The cursor was measured working on 2026-12-06. Lines in the history would fill the recorder with household data. A receipt line and a list item share only text, so a match in code would be guesswork.
- **Source:** [#43](https://github.com/thomas3650/coop/issues/43), [the spec](superpowers/specs/2026-12-06-receipts-in-home-assistant.md), [the research](research/2026-12-06-receipt-paging-static-read.md)

### D10: Refresh the login daily, before the refresh token expires
- **Date:** 2026-12-27 · **Status:** active
- **Decision:** Home Assistant refreshes the Coop login once a day, with a call it makes anyway, while the access token is still good. A refused refresh token is never sent again, but the login goes on with its access token until that expires or Coop has answered it with 401 for three hours.
- **Why:** Coop's refresh token does not outlive the seven-day access token, so a refresh that waits for the expiry, as the app's does, has been refused each time seen; the app then logs in again silently, which Coop's edge does not let Home Assistant do. It is one more request a day, of a kind the app sends, and the owner accepts that difference from the app. Coop has also answered 401 to an access token that worked again the same day.
- **Source:** [#56](https://github.com/thomas3650/coop/issues/56), [the spec](superpowers/specs/2026-12-27-daily-refresh.md)
