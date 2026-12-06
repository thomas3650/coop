# Domain language

The vocabulary this project uses for itself. Where a word here means something
different from its everyday sense, that's deliberate — use the project's meaning
everywhere: code, tests, docs, commit messages and conversation.

What the Coop app does is inferred from app 26.12.0 until a capture measures it
([`docs/research/`](research/README.md)).

## Coop

| Term | Danish | Definition | Not to be confused with |
|---|---|---|---|
| <a id="dl-owner"></a>**The owner** | — | The account holder whose Coop login the integration uses, and who owns this repo and its Home Assistant. | Not a family member at home, who uses the dashboard and has a Coop login of their own that this project does not use. |
| <a id="dl-shared-list"></a>**The shared list** | indkøbsliste | The one shopping list the owner's family shares between their own Coop logins; the only list the integration uses. | Not every list on the account — any other list is ignored. Not Indkøbte varer. |
| <a id="dl-item"></a>**Item** | vare | One line on the shared list: a name, an amount, and a state of `Normal` or `Completed`. An **open item** is one in state `Normal`. | Not a product from Coop's catalogue — an item added from Home Assistant is free text. |
| <a id="dl-indkobte-varer"></a>**Indkøbte varer** | Indkøbte varer | The items of the shared list in state `Completed` — where an item goes when it is ticked in the store. | Not a separate list; not something Home Assistant ever clears. |
| <a id="dl-mark-as-shopped"></a>**Mark as shopped** | — | Ticking an item, which moves it to Indkøbte varer. The API calls it **complete**. | Not delete: the item stays on the list, in Indkøbte varer. |
| <a id="dl-put-back"></a>**Put back** | — | Unticking an item in Indkøbte varer, which returns it to the open items. The API calls it **uncomplete**. | Not adding the item again. |
| <a id="dl-to-do-entity"></a>**The to-do entity** | — | The shared list in Home Assistant, as a to-do list entity named *Coop Shared list*: open items to do, Indkøbte varer completed. It adds, ticks and unticks; it never deletes or renames. | Not Home Assistant's own *Shopping list* integration, which keeps a list of its own. |
| <a id="dl-refresh-button"></a>**Refresh button** | — | The button entity *Coop Refresh list*, which reads the shared list and the [last receipt](#dl-last-receipt) from Coop at once. At most one read per 10 seconds: presses within that share one read. | Not a re-login: it never asks for MitID. |
| <a id="dl-receipt-interval"></a>**Receipt interval** | — | The hours between Home Assistant's own reads of the [last receipt](#dl-last-receipt), an option of the integration: 3 by default, from 1 to 24. | Not the [read interval](#dl-read-interval), which is the shared list's. |
| <a id="dl-read-interval"></a>**Read interval** | — | The minutes between Home Assistant's own reads of the shared list, an option of the integration: 60 by default, 15 at the least. | Not how fresh an agent's answer is: every tool reads Coop when called. |
| <a id="dl-remote-configuration"></a>**Remote configuration** | — | What the app fetches first: the login's endpoints and client id, the shopping-list service's base URL, its subscription key and its audiences. | Not a value in the app's code — none of these was found there. |
| <a id="dl-one-time-browser-login"></a>**One-time browser login** | — | The owner's single Coop login in their own browser during setup, which gives Home Assistant its first refresh token. After it, Home Assistant only refreshes. | Not a login Home Assistant repeats on its own: a refused refresh ends in Home Assistant's re-authenticate flow, which the owner starts. |
| <a id="dl-refresh-token"></a>**Refresh token** | — | The long-lived token Home Assistant keeps in its config entry and trades for a new access token. Treated as use-once: a rotated one is stored before the next request. | Not the owner's password, which Home Assistant never holds. Not the access token, which a request carries. |
| <a id="dl-account-lock"></a>**Account lock** | — | Coop refusing the owner's login, for whatever reason Coop has ([R-ACCOUNT-1](requirements.md#r-account-1)). | Not a refused refresh, which only means the owner logs in again. |
| <a id="dl-last-receipt"></a>**Last receipt** | seneste kvittering | The sensor *Coop Last receipt*: the owner's newest [receipt](#dl-receipt), its purchase time as the state and its store, total and lines as attributes. | Not a history of purchases: Home Assistant's history keeps no lines. |
| <a id="dl-get-receipts-action"></a>**Get receipts action** | — | The Home Assistant action *Coop: Get receipts*, which answers with the latest 25 receipts, every receipt since a date, or one receipt with its lines, and keeps nothing. | Not a sensor: nothing is read until it is called. |
| <a id="dl-receipt"></a>**Receipt** | kvittering | One of the owner's own purchases in a Coop store, as the app lists it: id, purchase time, store and total; and, read one at a time, its lines, discounts and totals. **Parsed** when its numbers add up; otherwise **unparsed**, answered with no lines. | Not the family's purchases: receipts belong to the owner's login. Not the printed till receipt, which the page also holds and which serves only as a cross-check. |
| <a id="dl-installation-id"></a>**Installation id** | — | The random id, 22 letters and digits, that Home Assistant makes once at setup and sends with the login, as the app sends its own. A re-login reuses it, so to Coop it is the same app logging in again. | Not a secret Coop gave, and not the owner's member number. |
| <a id="dl-refused-refresh"></a>**Refused refresh** | — | Coop answering a refresh of the session with a refusal (401, or 400 with `invalid_grant` or `token_inactive`). From then on Home Assistant sends nothing to Coop until the owner logs in again. | Not a temporary failure (Coop unreachable or an answer not understood), which leaves the login as it is. Not an [account lock](#dl-account-lock). |

## This project

| Term | Danish | Definition | Not to be confused with |
|---|---|---|---|
| <a id="dl-real-ha"></a>**The owner's real Home Assistant** | — | The Home Assistant the owner's family uses at home. Reached from here through the Home Assistant MCP tools only. | Not the **dev Home Assistant**, a disposable one on the Mac at `http://localhost:8123`. When either may hold the Coop login: [`AGENTS.md`, Live requests](../AGENTS.md#live-requests). |
| <a id="dl-capture"></a>**The capture** | — | A supervised session recording the Coop app's own traffic on an emulator, used normally ([`reverse-engineering.md`](reverse-engineering.md)). | Not a probe: nothing in it is sent by hand. |
| <a id="dl-scrubber"></a>**The scrubber** | — | What every capture goes through before anything derived from it is committed; it masks what [the redaction list](api-standard.md#redaction) names. | Not proof of safety on its own — the result is still read by hand. |
| <a id="dl-live-marker"></a>**`live` marker** | — | The pytest marker on a test that reaches the real Coop with the owner's credentials. A plain `uv run pytest` deselects it; a `-m live` run needs a fresh ask. | Not "slow" or "integration": the marker means a real request to Coop. |
| <a id="dl-live-guard"></a>**Live guard** | — | What stops an unmarked test reaching the owner's credentials: collection fails when a test not marked `live` sits in a module that imports the credentials loader, and the loader refuses to read `.env` during a test run unless that run's marker expression is exactly `live`. | Not the `live` marker itself, which only deselects. |
| <a id="dl-agent"></a>**Agent** | — | An AI assistant the owner connects to the MCP server, such as an agent App in Home Assistant, a terminal agent on the owner's machine, or Claude in the cloud. It reaches Coop only through the MCP server's tools, or through the [to-do entity](#dl-to-do-entity) when that is exposed to Assist. | Not a family member at home. Not this repo's coding agents, which call the MCP server only on the owner's fresh yes. |
| <a id="dl-mcp-server"></a>**MCP server** | — | The Coop integration's own MCP endpoint on the owner's Home Assistant, with tools for the shared list and the owner's receipts and nothing else. | Not Home Assistant's built-in MCP Server, which this project does not use ([D7](decisions.md#d7-one-integration-holds-the-coop-session-and-the-mcp-server)), and not the Home Assistant MCP tools this repo's coding agents use to reach the owner's real Home Assistant. |
| <a id="dl-mcp-token"></a>**MCP token** | — | The one secret an agent sends to the MCP server. The owner creates it in the integration's options; it is shown once, and Home Assistant keeps only its SHA-256 fingerprint. A new one replaces the old; removing it turns the MCP server off. | Not a Home Assistant access token: it reaches the Coop tools and nothing else in the house. Not a Coop token. |
