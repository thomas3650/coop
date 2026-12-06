# Talking to Home Assistant: this repo's facts

## This repo's business

The Coop custom integration on [the owner's real Home Assistant](../domain-language.md#dl-real-ha): its config entry, its options (the [MCP token](../domain-language.md#dl-mcp-token)) and its [MCP server](../domain-language.md#dl-mcp-server), nothing else. Version 1 has no entity: no to-do entity, no refresh button, no sensor.

## Not this repo's

Dashboards, automations, areas, labels, and other integrations or add-ons.

## The Coop MCP server is a live request

Every tool call to the Coop MCP server on the owner's real Home Assistant, or on a dev Home Assistant logged in to the real Coop, is a request to Coop on the owner's login. It needs the owner's fresh yes, as any live request does ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)). A yes covers that one run.

| Tools | What they do to the owner's account |
| --- | --- |
| `get_shared_list`, `list_receipts`, `get_receipt` | Read only; a `get_receipt` for a receipt still cached (the 100 most recently read, until Home Assistant restarts) sends nothing |
| `add_item`, `mark_as_shopped`, `put_back` | Change the family's real list, then read it. Ask for each change, naming the items |

No tool deletes, clears or renames, so an item added by mistake stays until someone deletes it in the Coop app.

## Never

- **Never call a Coop MCP tool without the owner's fresh yes** (above).
- **Never create, replace or remove the MCP token without asking:** a new one stops every agent that holds the old one.
- **Never write the MCP token anywhere in this repo,** or in a doc, issue, PR or log.
- **Never replay a change after an unknown outcome** (timeout or dropped connection): read the list back first, on a yes.
- **Never let an unscrubbed Home Assistant log leave the session:** scrub it first and take only the lines the question needs into a doc, issue, or PR. List and receipt content is personal data ([redaction](../api-standard.md#redaction)).

## One session at a time

This project runs one Coop session at a time ([R-ACCOUNT-2](../requirements.md#r-account-2), [`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)). The Coop integration on the owner's real Home Assistant holds the session. Before a capture, a live test run, or a dev Home Assistant pointed at the real Coop, disable the integration (`ha_set_integration`) on the owner's yes, and enable it again afterwards on a fresh yes.

## The way to the box

Reached through the Home Assistant MCP tools (`ha_*`) only; no `curl`, REST, websocket, or SSH fallback. The Coop MCP server is reached only through an MCP client the owner has registered with the MCP token, on a fresh yes; never by a request built by hand.

## Where the Home Assistant MCP tools are registered

The Home Assistant MCP tools (`ha_*`), not the Coop MCP server, are registered in Antigravity's user config (`~/.gemini/config/mcp_config.json` / Customizations). There is no `.mcp.json` in this repo, and its token stays out of this repo.

## Dev Home Assistant

`http://localhost:8123` — a disposable local Home Assistant driven through the Chrome browser ([R-REPO-2](../requirements.md#r-repo-2)). Separate from the owner's real Home Assistant, and still subject to the one-Coop-session-at-a-time rule when pointed at the real Coop.

## Files on the box

Installed and updated as a HACS custom repository (`ha_manage_hacs`, on the owner's yes) ([R-SETUP-2](../requirements.md#r-setup-2)).

## Tools this repo has no business with

Any dashboard, automation, area, label, or add-on management tools.
