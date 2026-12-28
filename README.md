# coop

A Home Assistant custom integration that shows the shared family shopping list from the Danish
Coop app in Home Assistant, and gives agents that list and the owner's own Coop receipts through an
MCP server on the owner's Home Assistant. There is no public Coop API, so this repo also holds a Coop API client built on the
app's own API, as the app is seen to use it. For the owner's own Home Assistant, with the owner's
own Coop login; not for other Coop members ([decisions](docs/decisions.md)).

What it is for: [requirements](docs/requirements.md). Documentation map:
[`docs/README.md`](docs/README.md). The rules every change follows: [`AGENTS.md`](AGENTS.md).

## What it does

- **The shared list in Home Assistant:** a to-do entity, shown in the *To-do lists* dashboard and
  in Home Assistant's own *To-do list* card. The family adds an item, ticks it
  ([marks it as shopped](docs/domain-language.md#dl-mark-as-shopped)) and unticks it
  ([puts it back](docs/domain-language.md#dl-put-back)), and a
  [refresh button](docs/domain-language.md#dl-refresh-button) reads the list at once.
- **Receipts in Home Assistant:** a [Last receipt](docs/domain-language.md#dl-last-receipt) sensor
  shows when, where, the total and what was bought, and the
  [get receipts](docs/domain-language.md#dl-get-receipts-action) action answers a script or Assist
  with the latest 25 receipts, every receipt since a date, or one receipt with its lines.
- **An MCP server for agents**, served by Home Assistant itself: an agent reads the
  [shared list](docs/domain-language.md#dl-shared-list), adds items,
  [marks one as shopped](docs/domain-language.md#dl-mark-as-shopped) and
  [puts one back](docs/domain-language.md#dl-put-back), and reads the owner's
  [receipts](docs/domain-language.md#dl-receipt): the latest 25, or every one since a date.
- **Never deletes:** neither Home Assistant nor a tool deletes or renames an item or clears
  Indkøbte varer ([D1](docs/decisions.md#d1-never-delete-items-or-clear-indkøbte-varer)). Taking
  an item off the list is ticking it.
- **Calls Coop gently:** the list is read once per [read interval](docs/domain-language.md#dl-read-interval)
  (an hour by default), on the refresh button, after each change, and when an agent calls a tool;
  the last receipt once per [receipt interval](docs/domain-language.md#dl-receipt-interval) (3 hours
  by default) and on the refresh button; one call at a time.

## Install

As a HACS custom repository: in HACS, add this repository's GitHub address as a custom repository
of type *Integration*, install **Coop**, and restart Home Assistant. HACS installs the release's
zip, which carries the client inside it ([releasing](docs/releasing.md)).

## Set up

The login is the owner's Coop login, approved with MitID, once
([one-time browser login](docs/domain-language.md#dl-one-time-browser-login)). The browser stops
at addresses only the Coop app can open, so the setup asks for three pastes. Keep the setup dialog
open throughout.

1. **Add the integration:** *Settings → Devices & services → Add integration → Coop*. Home
   Assistant reads the Coop app's configuration; if it cannot, it says so and offers to try again.
2. **Open the Coop login:** the dialog's link opens in a new tab. Enter your email or phone number.
3. **First paste:** Coop shows **Log ind med MitID**. **Before you press Fortsæt**, copy that page's
   address from the address bar, paste it into the dialog and submit.
4. **Second paste:** open the next link the dialog shows, in the same browser, and log in with
   MitID. You end on a Coop page that asks to open the app. Copy that page's address, paste it and
   submit.
5. **Third paste:** open the last link. It ends on an error page at an address starting with
   `https://mobile-app/auth-redirect`. Copy that whole address, paste it and submit, within a few
   minutes. If Coop refuses it, the dialog gives a new link to start the login again.

   When the browser still remembers a Coop login, the first link may go straight to that
   `https://mobile-app/auth-redirect` address: paste it at once. If the dialog says an address is
   from an earlier login, close the old Coop tabs and the dialog, open the login again, and open its
   link in a private window. A re-login that was left at its second or third paste asks whether to
   continue or to start again: start again.
6. **The list:** if the Coop account has one shopping list, it is used. With several, choose the
   shared one.

After setup, Home Assistant reads the list and the last receipt once, then the list once per read
interval and the last receipt once per receipt interval. Besides that, Coop is called only when
someone changes the list, presses the refresh button, calls the get receipts action, or an agent
calls a tool.

### Show the list on a dashboard

The list is the entity **Coop Shared list**, on the device **Coop**. It shows in the *To-do lists*
dashboard in the sidebar with no setup. To put it on another dashboard, add the **To-do list** card
and choose that entity; the card's options can hide the shopped items and make a tap tick an item.
Add the **Coop Refresh list** button next to it: the card has no refresh of its own.

- **Adding** an item adds it to the Coop list with quantity 1.
- **Ticking** an item moves it to Indkøbte varer, as ticking it in the app does; **unticking** puts
  it back. An item with a quantity above 1 shows it as `Antal: N`.
- **Renaming, editing the description or deleting** an item is refused, and nothing changes in Coop.
- **Assist:** the entity may be exposed to Assist. Adding and ticking by voice then work; a voice
  request to remove an item is refused.

### The read interval

*Settings → Devices & services → Coop → Configure → Read interval*: the minutes between Home
Assistant's reads of the list, 60 by default, from 15 to 1440. Each read is one call on the owner's
Coop login. The change costs no read of its own; it applies from the next read.

### The last receipt

The sensor **Coop Last receipt**, on the device **Coop**, has the purchase time as its state. Its
attributes are the store, the total in øre and in kroner, whether the receipt was parsed, and for a
parsed receipt the number of lines and the lines themselves: text, quantity, line total and
discounts. A receipt whose lines differ from the total by up to 1.00 kr (while the till total
agrees) still shows its lines with a `warning`; a larger mismatch shows no lines. Home Assistant's
history keeps
every attribute except the lines.

Each read is one call for the receipt list; a purchase not seen before adds one call for its page.
After a restart of Home Assistant, the newest receipt's page is read again.

*Settings → Devices & services → Coop → Configure → Receipt interval*: the hours between reads of
the last receipt, 3 by default, from 1 to 24. The **Coop Refresh list** button reads the last
receipt too.

### The get receipts action

*Developer tools → Actions → Coop: Get receipts*, or a script, with the response kept in a
variable. Nothing is read until it is called.

| Given | Answer | Calls on Coop |
| --- | --- | --- |
| nothing | the latest 25 receipts: id, purchase time, store and total | one |
| **Since**, a date | every receipt bought on or after that day, and whether the answer reached the day | one per 25 receipts, 2 seconds apart, 10 at most (250 receipts) |
| **Receipt id** | that receipt with its lines | none if Home Assistant has read it before; otherwise one, or two when the id is not among the receipts already read |

A date and a receipt id together are refused. Lines come for one receipt at a time.

### An agent in the house

An [agent](docs/domain-language.md#dl-agent) running in Home Assistant, such as an AI conversation
agent or an agent App, reaches the list in one of two ways, or both:

| | Through Assist: the to-do entity | Through the Coop MCP server |
| --- | --- | --- |
| Needs | *Coop Shared list* exposed to Assist (*Settings → Voice assistants → Expose*), and a conversation agent allowed to control Home Assistant | The [MCP token](#create-the-mcp-token), and the agent connected ([below](#connect-an-agent)) |
| Reads | The list as Home Assistant last read it: up to one [read interval](#the-read-interval) old, unless the *Coop Refresh list* button is pressed first | Fresh from Coop on every call |
| Changes | Add an item; mark one as done (shopped). A request to remove one is refused | Everything in [the tools](#the-tools): add many at once, mark as shopped, put back |
| Receipts | The [Last receipt](#the-last-receipt) sensor and, from a script, the [get receipts action](#the-get-receipts-action) | Yes |

How an agent uses the list, either way:

- **Taking an item off the list is marking it as shopped.** Nothing can be deleted or renamed;
  asking only returns a refusal. A shopped item can be put back (MCP only).
- **Add everything in one call:** `add_item` takes all the names at once. Names are free text, as
  the family writes them (usually Danish); the quantity is always 1.
- **Item ids come from the list:** read it first, then mark as shopped or put back by id.
- **Do not poll.** Read the list when someone asks; every MCP call is a call on the owner's Coop
  login.
- **"The Coop login has expired"** means the owner must re-authenticate in Home Assistant. Tell the
  owner, and do not retry.

### Create the MCP token

The MCP server is off until an [MCP token](docs/domain-language.md#dl-mcp-token) exists.

1. *Settings → Devices & services → Coop → Configure → Create MCP token*.
2. Copy the token: it is shown once. Home Assistant keeps only its fingerprint (SHA-256), so a lost
   token cannot be shown again; create a new one.
3. Submit to turn it on. A new token replaces the one before, which stops working.

*Remove MCP token* turns the MCP server off.

### Connect an agent

| | |
| --- | --- |
| Address | `https://<your Home Assistant>/api/coop_dk/mcp` (or `http://` on the home network; an App on the same Home Assistant usually reaches it at `http://homeassistant:8123/api/coop_dk/mcp`) |
| Transport | MCP Streamable HTTP |
| Header | `Authorization: Bearer <token>` |

Claude Code:

```bash
claude mcp add --transport http coop https://<your-ha>/api/coop_dk/mcp --header "Authorization: Bearer <token>"
```

Or in a project's `.mcp.json`, Claude Code's JSON shape; other clients name these keys differently:

```json
{
  "mcpServers": {
    "coop": {
      "type": "http",
      "url": "https://<your-ha>/api/coop_dk/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

Claude's cloud connectors reach Home Assistant from the internet, so Home Assistant needs a public
HTTPS address (Nabu Casa or a reverse proxy). Setting that up is the owner's, outside this repo.

### The tools

| Tool | Does | Calls to Coop |
| --- | --- | --- |
| `get_shared_list` | The open items and Indkøbte varer: each item's id, name and amount | A read of the list |
| `add_item` | Adds 1–50 free-text items, each with amount 1, in one call; answers the added items and the list | One add, then a read of the list |
| `mark_as_shopped` | Moves an open item to Indkøbte varer; answers the list | One change, then a read of the list |
| `put_back` | Moves an item in Indkøbte varer back to the open items; answers the list | One change, then a read of the list |
| `list_receipts` | The owner's latest 25 receipts: id, purchase time, store and total. With `since`, a date, every receipt bought on or after that day, and whether the answer reached the day | A read of the receipt list; with `since`, one per 25 receipts, 2 seconds apart, 10 at most |
| `get_receipt` | One receipt's lines, quantities, prices, discounts and totals (with a `warning` if the lines differ from the total by up to 1.00 kr), or *unparsed* on a larger mismatch or unknown layout | A read of the receipt; none while it is cached (the 100 most recently read, until Home Assistant restarts) |

Besides those calls:

- the first tool call after Home Assistant starts also reads the Coop app's configuration;
- any call may first refresh the session's access token;
- `mark_as_shopped` and `put_back` read the list once more when the id is not in the last read;
- `get_receipt` reads the receipt list first when the id is not in the last one.

An agent cannot delete, clear or rename anything, and does not see a receipt's member number,
transaction or receipt numbers, payment lines or the store's address
([R-RECEIPT-2](docs/requirements.md#r-receipt-2)).

### When Coop refuses the login

Home Assistant renews the saved login once a day
([daily refresh](docs/domain-language.md#dl-daily-refresh)). When Coop refuses that and the login
has [ended](docs/domain-language.md#dl-ended-login), the next read or tool call says that the login
has expired, and Home Assistant asks
to re-authenticate the Coop integration. Until then the to-do entity is unavailable, every tool
answers the same, and nothing is sent to Coop. Re-authenticate with the same three pastes as setup;
the chosen list, the read interval and the MCP token stay as they are.

## Development

Python at the floor `pyproject.toml` sets, and `uv`:

```bash
uv sync
```

Where credentials live: [`AGENTS.md`](AGENTS.md), Secrets. `.gitignore` covers
`.env`.

## Commands

The gates. None sends a request to Coop: the suite deselects tests marked `live`.

```bash
./scripts/check
```

Or each gate individually:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run mypy
uv run python scripts/check_links.py
```

| Runnable | What it costs |
|---|---|
| `uv run pytest -m live` | Real requests to Coop with the owner's login. **Ask the owner first, every time.** No test is marked `live` yet. |
| The doc link check (the last gate above) | Reads the repo's Markdown files; no network request. |

The bump step for a releasing PR ([releasing](docs/releasing.md)), with the PR's title in single
quotes, and the release zip as the release workflow builds it:

```bash
uv run python scripts/release_check.py release-pr --title='fix: …'
uv run python scripts/build_zip.py /tmp/coop_dk.zip
```

| Runnable | What it costs |
|---|---|
| The bump step | Fetches `main` from GitHub; edits the manifest's version and the changelog, and commits nothing. |
| The zip build | Writes one zip file; no network request. |

A recorded capture, as one file per request through [the scrubber](docs/domain-language.md#dl-scrubber), in an environment of its own:

```bash
uv run --no-project --with mitmproxy --with-editable ./packages/coop-client python scripts/export_flows.py .captures/<name>.flows .captures/<name>/ [--ask-secret ...]
uv run --no-project --with mitmproxy --with-editable ./packages/coop-client python scripts/export_flows_selfcheck.py
```

| Runnable | What it costs |
|---|---|
| The flow export | Reads one capture file and writes into the folder it is given, which must be empty; no request to Coop. uv fetches mitmproxy from PyPI when its cache lacks it. Each `--ask-secret` prompts, without echo, for a known value, which is then masked in every spelling the scrubber knows; the export does not write it to disk. `.captures/` is gitignored; the output is still read by hand before anything from it is committed. |
| The export self-check | Writes a made-up capture into a temporary folder, exports it and fails if a planted secret survives; no request to Coop. |

The dev Home Assistant at `http://localhost:8123`, with the integration linked from the working
tree; its config folder is gitignored:

```bash
scripts/develop
```

| Runnable | What it costs |
|---|---|
| The dev Home Assistant | Starting it sends nothing to Coop. Setting up the integration does: reading the app's configuration, the login, and reading the lists; so does loading it after that (one read of the list, one of the receipt list and one of the newest receipt), every read interval, every receipt interval, every call of the get receipts action, every change from the to-do entity, a press of the refresh button, every MCP tool call, and the confirm step of a re-login. On the real Coop each needs the owner's yes, and the owner's real Home Assistant must not hold the Coop login at the same time ([`AGENTS.md`, Live requests](AGENTS.md#live-requests)). |
