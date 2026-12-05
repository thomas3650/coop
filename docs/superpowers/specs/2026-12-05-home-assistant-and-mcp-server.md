# Home Assistant and the Coop MCP server — design

**Issue:** [#27](https://github.com/thomas3650/coop/issues/27). **Builds on:** the
[phase 1 spec](2026-10-20-coop-shopping-list-design.md), whose
[§4](2026-10-20-coop-shopping-list-design.md#4-the-home-assistant-integration) stays the design of the to-do
entity, the refresh button and polling. This spec decides how Home Assistant hosts the Coop session and an
MCP server beside it. **Plan:** Plan 2B, written after this spec is approved, for
[#28](https://github.com/thomas3650/coop/issues/28)–[#31](https://github.com/thomas3650/coop/issues/31).

**Serves:** [R-MCP-1](../../requirements.md#r-mcp-1), [R-MCP-2](../../requirements.md#r-mcp-2),
[R-MCP-3](../../requirements.md#r-mcp-3) (new), [R-SETUP-1](../../requirements.md#r-setup-1) (reworded),
[R-LIST-1](../../requirements.md#r-list-1)–[R-LIST-7](../../requirements.md#r-list-7),
[R-SETUP-2](../../requirements.md#r-setup-2), [R-ACCOUNT-1](../../requirements.md#r-account-1)–[R-ACCOUNT-3](../../requirements.md#r-account-3),
[R-REPO-1](../../requirements.md#r-repo-1), [R-REPO-2](../../requirements.md#r-repo-2).

## Intent

The owner wants agents to use the shared list: an agent App inside Home Assistant (the owner's `ha-claude`),
Claude Code or Gemini CLI on the owner's machines, and later Claude in the cloud. **The main use case is an
agent using the MCP server** (owner, 2026-12-05). The family's dashboard stays as the phase 1 spec designed it.
Both run on the one Coop login ([R-ACCOUNT-2](../../requirements.md#r-account-2)).

## What the capture settled

From [the first capture](../../research/2026-12-05-first-capture.md):

- The login is email or phone, then MitID approved in the MitID app. The owner accepts that for the one-time
  browser login and for a re-login after a refused refresh; Home Assistant never logs in on its own
  (owner, 2026-12-05). [R-SETUP-1](../../requirements.md#r-setup-1) is reworded to say so.
- The redirect URI is `https://mobile-app/auth-redirect`, an https URL on a host that does not resolve. A
  desktop browser is expected to stop there with an error page and the `code` in its address bar, so "log in in
  a browser, paste back the address it ends on" is expected to work. The capture did not show how the MitID step
  hands back to the login, so Plan 2A's live login proves it before Home Assistant is built on it.
- One `Bearer` token covers the shopping list; a second session did not log the phone out.

## The decision: one custom integration (option A)

The owner chose A ([D7](../../decisions.md#d7-one-integration-holds-the-coop-session-and-the-mcp-server)).

| Option | What | Why not |
|---|---|---|
| **A, chosen** | The custom integration owns the Coop client, the session, the to-do entity, the refresh button **and an MCP endpoint** on Home Assistant's own HTTP server | — |
| B | An HA App owns the session and the MCP server; a thin integration gives the to-do entity | Two parts, a local API with its own key between them, two release artefacts. Claude's cloud connectors need a public HTTPS address on port 443: A rides the one the owner's Home Assistant already has; B needs the App's port published and a second way in |
| A′ | The integration registers its tools with Home Assistant's built-in MCP Server, served at `/api/mcp/<id>` | Home Assistant serves an integration's tool set only to **admin** users, so every agent would hold a token that controls the whole house. Its OAuth sign-in also fits headless cloud terminals and Gemini CLI badly |

## Clients and how they reach it

What each client supports was read from the vendors' docs on 2026-12-05.

| Client | Connects from | Reaches the endpoint at | Signs in with |
|---|---|---|---|
| An agent App in Home Assistant (`ha-claude`) | Home Assistant's internal network | Home Assistant's internal address, through the App's `extra_mcp` | The MCP token, through the App's `extra_mcp_auth` |
| Claude Code or Gemini CLI on the owner's machine | That machine | Home Assistant's address on the home network | The MCP token in a header |
| Claude custom connectors (web, desktop, mobile) and Claude Code on the web | Anthropic's cloud | Home Assistant's public HTTPS address, on port 443 | The MCP token, as the connector's API key (`Authorization: Bearer`) |
| The Gemini app's Connected Apps | — | Not supported: it signs in by OAuth only | — |

Giving Home Assistant a public address (Nabu Casa or a proxy) is the owner's, outside this repo.

## The design

### One path to Coop

- The integration's data coordinator is the only thing that calls the Coop client. The to-do entity, the
  refresh button and every MCP tool go through it, so the dashboard and the agents see the same state.
- Calls to Coop are made one at a time.
- A read tool answers from the coordinator's last data, with its time, and makes no call to Coop.
- After each write, the coordinator re-reads the list, as the phase 1 spec has it for the dashboard.
- While the coordinator is backing off or waiting for re-authentication, a tool that would call Coop answers
  with an error and does not call it.

### The MCP endpoint

- **Where:** `POST /api/coop_dk/mcp` on Home Assistant's HTTP server. Off until the owner creates an MCP token.
- **Transport:** MCP Streamable HTTP, stateless, each answer a plain JSON body; no SSE, no session id. A
  `GET` answers 405.
- **Methods:** `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`. Anything else
  answers `METHOD_NOT_FOUND`.
- **Built by hand,** with no MCP library: five methods are small, and Home Assistant pins its own `mcp`
  version, which an integration's dependency would have to match.

### The MCP token

- **Not a Home Assistant token.** The endpoint does not use Home Assistant's login, so an agent's token can
  reach the Coop tools and nothing else in the house.
- **Creating it:** the integration's options offer "Create MCP token". It makes 32 random bytes, shows the
  token once, and keeps only its SHA-256 digest in the config entry. Creating a new one replaces the old.
  "Remove MCP token" turns the endpoint off.
- **Checking it:** every request carries `Authorization: Bearer <token>`. The digest of what it sends is
  compared with the stored digest in constant time. A missing or wrong token answers 401 and counts as a failed
  login for Home Assistant's own IP ban, when the owner has turned that on.
- **Never logged,** in full or in part.

### The tools

Every tool's input is checked at the edge against its schema: unknown fields, wrong types and over-long text
are refused with a tool error before anything else runs ([`AGENTS.md`, rule 9](../../../AGENTS.md#non-negotiable-rules)).

| Tool | Input | Does | Calls Coop |
|---|---|---|---|
| `get_shared_list` | none | Returns the open items and Indkøbte varer: each item's id, name and amount, and when the list was last read | No |
| `add_item` | `name`: text, 1–100 characters after trimming | Adds a free-text item with quantity 1 ([D2](../../decisions.md#d2-phase-1-list-scope)) | Yes, then re-reads |
| `mark_as_shopped` | `item_id`: an open item's id | [Marks it as shopped](../../domain-language.md#dl-mark-as-shopped) | Yes, then re-reads |
| `put_back` | `item_id`: an id in Indkøbte varer | [Puts it back](../../domain-language.md#dl-put-back) | Yes, then re-reads |
| `refresh` | none | Re-reads the list now | Yes |

- An `item_id` must name an item in the coordinator's last data, in the right state; otherwise the tool refuses
  without calling Coop.
- **No tool deletes an item, clears Indkøbte varer or renames an item,** and the integration has no code path to
  Coop's delete call ([D1](../../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer)).

### Limits that protect the account

[R-MCP-3](../../requirements.md#r-mcp-3) and [R-ACCOUNT-1](../../requirements.md#r-account-1): a looping agent
must not make Home Assistant hammer Coop.

- `refresh` re-reads at most once every 5 minutes; inside that, it answers like `get_shared_list`.
- The tools that call Coop get at most 30 calls an hour between them. Past that, they answer with an error
  naming when the next call is allowed.
- The dashboard's own actions are not counted: a family member is not a loop.

### Home Assistant's own delete path

Home Assistant's built-in Assist tools include `HassListRemoveItem`. Its handler calls the to-do entity's
delete directly, without checking that the entity supports delete. So:

- the to-do entity does not advertise delete support **and** refuses a delete with a Home Assistant error,
  pinned by a test;
- the owner leaves the Coop list unexposed to Assist; the README says so.

### Setup

As the phase 1 spec's §4, with what the capture settled:

1. The config flow shows the authorization link. The owner logs in in a browser, with email and MitID.
2. The browser stops at `https://mobile-app/auth-redirect?…` with an error page (to be proven by Plan 2A's live
   login). The owner pastes that address into the flow, which takes the `code` from it and exchanges it.
3. One list: it is used. Several: the owner picks one.
4. The MCP token is created later, from the options, only if the owner wants the endpoint.

Re-authentication uses the same paste-back flow and keeps the list and the MCP token.

## Testing

- Offline, against the fake Coop that replays the scrubbed captures.
- The endpoint, in tests through Home Assistant's test client: a missing or wrong token is refused;
  `initialize`, `tools/list` and `tools/call` for each tool; malformed input; the limits; the state after a
  write; and that `tools/list` holds no delete, clear or rename tool.
- The dev Home Assistant on the Mac, against the fake Coop: the Chrome check of the phase 1 spec's §5, plus an
  MCP client calling each tool, its result seen on the dashboard card.

## Docs this changes

In the same PR as this spec: [`requirements.md`](../../requirements.md) (R-MCP-1–3, R-SETUP-1) and
[`decisions.md`](../../decisions.md) (D7). After the owner approves this spec, in the same PR:
[`architecture.md`](../../architecture.md) (the MCP endpoint in the integration; an agent → integration
contract; where the MCP token's digest lives), [`security.md`](../../security.md) (the MCP token as a secret;
the endpoint as an input from outside; its nevers and checks), [`domain-language.md`](../../domain-language.md)
(**agent**, **MCP server**, **MCP token**) and
[`skills/talking-to-home-assistant.md`](../../skills/talking-to-home-assistant.md) (an MCP tool call on the
owner's real Home Assistant is a live request to Coop).

## Not in this phase

- The Gemini app, or any client that signs in by OAuth only
- OAuth sign-in for the MCP endpoint
- Registering the tools with Home Assistant's built-in MCP Server (A′)
- More than one MCP token, or a token per agent
- An HA App
- Exposing Home Assistant to the internet (the owner's)
- Product search, quantity editing, renaming, more than one list (as the phase 1 spec)
