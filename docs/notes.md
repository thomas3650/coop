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
- 2026-12-02 **(owner)**: The project must also expose an MCP server for the shared list; whether Home Assistant runs as a single custom integration or an HA App paired with a thin custom integration stays open to be decided before Home Assistant work starts ([#27](https://github.com/thomas3650/coop/issues/27)).
- 2026-12-05 **(owner)**: The Coop login needing MitID approval on the owner's phone is acceptable for the one-time browser login and for a re-login after a refused refresh; Home Assistant never logs in on its own ([#9](https://github.com/thomas3650/coop/issues/9), [#27](https://github.com/thomas3650/coop/issues/27)).
- 2026-12-05 **(owner)**: Other agents on the home network must be able to use the MCP server, not only an agent on the owner's machine ([#27](https://github.com/thomas3650/coop/issues/27)).
- 2026-12-05 **(owner)**: The main use case is an agent using the MCP server; later that includes Gemini and Claude agents in cloud terminals ([#27](https://github.com/thomas3650/coop/issues/27)).
