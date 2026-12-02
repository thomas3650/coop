# Talking to Home Assistant: this repo's facts

## This repo's business

The Coop custom integration and the [shared list](../domain-language.md#dl-shared-list)'s to-do entity on [the owner's real Home Assistant](../domain-language.md#dl-real-ha), nothing else.

## Not this repo's

Dashboards (adding the list card to the real dashboard is the owner's job), automations, areas, labels, and other integrations or add-ons.

## Never

- **Never delete an item from the Coop list or clear Indkøbte varer** (`ha_remove_todo_item` or "remove completed items" on the Coop list's entity): not from here, whatever the reason ([R-LIST-6](../requirements.md#r-list-6), [D1](../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer)).
- **Never add or tick an item on the real list without asking for that action:** `ha_set_todo_item` changes the family's real list — ask for each one, or use the dev Home Assistant instead.
- **Never press the integration's refresh button or call `homeassistant.update_entity` without asking:** `ha_call_service` sends a live request to Coop ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)).
- **Never let an unscrubbed Home Assistant log leave the session:** scrub it first and take only the lines the question needs into a doc, issue, or PR. List content is personal data ([redaction](../api-standard.md#redaction)).
- **Never replay a change after an unknown outcome** (timeout or dropped connection): read the state back first.

## One session at a time

This project runs one Coop session at a time ([R-ACCOUNT-2](../requirements.md#r-account-2), [`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)). The Coop integration on the owner's real Home Assistant holds the session. Before a capture, a live test run, or a dev Home Assistant pointed at the real Coop, disable the integration (`ha_set_integration`) on the owner's yes, and enable it again afterwards on a fresh yes.

## The way to the box

Reached through the Home Assistant MCP tools (`ha_*`) only; no `curl`, REST, websocket, or SSH fallback.

## Where the MCP server is registered

Antigravity's user config (`~/.gemini/config/mcp_config.json` / Customizations). There is no `.mcp.json` in this repo, and the token stays out of this repo.

## Dev Home Assistant

`http://localhost:8123` — a disposable local Home Assistant driven through the Chrome browser ([R-REPO-2](../requirements.md#r-repo-2)). Separate from the owner's real Home Assistant, and still subject to the one-Coop-session-at-a-time rule when pointed at the real Coop.

## Files on the box

Installed and updated as a HACS custom repository (`ha_manage_hacs`, on the owner's yes) ([R-SETUP-2](../requirements.md#r-setup-2)).

## Tools this repo has no business with

`ha_remove_todo_item` (never delete from the Coop list, [R-LIST-6](../requirements.md#r-list-6)), plus any dashboard, automation, area, label, or add-on management tools.
