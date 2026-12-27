# Architecture

This repo holds two runtime parts — a Coop API client and the Home Assistant custom integration
that uses it — together with offline capture, verification, and release tooling.

This doc says how the repo is cut into parts and why: who owns what, the contracts across their
borders, and where data lives. The rules for the borders are in
[way-of-working §6](way-of-working.md#6-names-and-boundaries). This doc changes when the cut
changes, not for every feature. A feature's design is in its spec, and the code is the source for
the details.

## The parts

| Part | Owns | Speaks | Decided in |
| --- | --- | --- | --- |
| Coop API client | The login from a browser, the session and its refresh, the shopping-list calls (no delete call), the receipt calls and the receipt parser, plus [the scrubber](domain-language.md#dl-scrubber); knows nothing of Home Assistant | [Coop](domain-language.md#coop) | [D3](decisions.md#d3-one-public-repo-for-client-and-integration) |
| Home Assistant integration | Bundles the client inside its release zip, and is cut in four: | [Coop](domain-language.md#coop) and [This project](domain-language.md#this-project) | [D3](decisions.md#d3-one-public-repo-for-client-and-integration), [D7](decisions.md#d7-one-integration-holds-the-coop-session-and-the-mcp-server) |
| — the hub | The one Coop session, every call to Coop one at a time, the walk back through the receipt list and the spacing between walks, the cache of parsed receipts; stops calling Coop once the [login has ended](domain-language.md#dl-ended-login), and starts stopped after a restart or reload until the owner logs in again | | [D8](decisions.md#d8-receipts-read-through-the-mcp-server), [D9](decisions.md#d9-receipts-in-home-assistant-paged-back-to-a-date) |
| — the entities | The coordinator, which reads the list through the hub once per [read interval](domain-language.md#dl-read-interval) and takes every other read of it; the to-do entity for the shared list, which adds, ticks and unticks, and refuses rename and delete; the receipt coordinator, which reads the last receipt once per [receipt interval](domain-language.md#dl-receipt-interval); the [Last receipt](domain-language.md#dl-last-receipt) sensor; the [refresh button](domain-language.md#dl-refresh-button), which asks both coordinators to read; the [get receipts action](domain-language.md#dl-get-receipts-action) | | [D1](decisions.md#d1-never-delete-items-or-clear-indkøbte-varer), [D9](decisions.md#d9-receipts-in-home-assistant-paged-back-to-a-date) |
| — the MCP endpoint | The [MCP token](domain-language.md#dl-mcp-token) check, the six tools and the check of their input; no tool deletes, clears or renames | | [D1](decisions.md#d1-never-delete-items-or-clear-indkøbte-varer), [D7](decisions.md#d7-one-integration-holds-the-coop-session-and-the-mcp-server) |
| — setup | The paste-back login, the choice of list, re-authentication, creating or removing the MCP token, the read interval and the receipt interval | | [D7](decisions.md#d7-one-integration-holds-the-coop-session-and-the-mcp-server) |
| Capture and release tooling | Exporting recorded app captures through [the scrubber](domain-language.md#dl-scrubber), offline repo gates, dev Home Assistant launch, and HACS zip packaging | [This project](domain-language.md#this-project) | [D6](decisions.md#d6-keep-custom-hacs-release-pipeline) |

The borders inside the integration:

- Only the hub calls the client's shopping-list and receipt calls; every tool and entity goes
  through it. Setup calls the client itself, for the login and the list of lists, before a hub
  exists.
- **The background calls** are the two coordinators' reads: the list once when the integration
  loads and then once per read interval, and the last receipt once when it loads and then once per
  receipt interval. The first call to Coop a day or more after the last refresh brings the
  [daily refresh](domain-language.md#dl-daily-refresh) with it. A failed read waits for the next one. Every other call to Coop starts with
  something a person or an agent did: a change to the list, the refresh button, the get receipts
  action, a tool call, or a step of setup or re-authentication the owner submits.
- **The hub tells the coordinator about every read of the list,** so a tool's read or a change's
  read updates the entities at no extra call.
- **One call to Coop at a time,** across all agents and entities. Once the login has ended the hub
  sends nothing until the owner logs in again, which reloads the integration with a new hub.

## Contracts

Every border a part crosses: to another part, and to an outside service (Coop's endpoints, Home
Assistant). A change to a contract between two parts changes both sides in the same PR, or is
versioned.

| Between | How | Defined in |
| --- | --- | --- |
| Agent → Home Assistant integration | MCP Streamable HTTP, stateless, plain JSON answers, at `POST /api/coop_dk/mcp` on Home Assistant's own HTTP server, with `Authorization: Bearer` and the MCP token. Off (404) without a token; `initialize`, `ping`, `tools/list` and `tools/call`; six tools with an input schema each | [the version 1 spec](superpowers/specs/2026-12-05-home-assistant-and-mcp-server.md#the-mcp-endpoint) |
| Home Assistant integration → Coop API client | Calls on the client's published interface; raw Coop payloads stay inside the client | The client's public interface |
| Coop API client → Coop services | HTTPS requests matching observed app traffic (remote configuration, login, token refresh, shopping list, receipts) | [`api.md`](api.md) |
| Home Assistant integration → Home Assistant | A config entry with a config flow, an options flow and re-authentication, one HTTP view, a to-do entity, a button entity and a sensor on one device, and one action that only returns a response | Home Assistant's integration contract |
| Capture tooling → Local capture files | Read-only export through [the scrubber](domain-language.md#dl-scrubber) into an empty output folder | [`api-standard.md`](api-standard.md#redaction) |

## Where data lives

| Data | Where | Owned by | Personal data |
| --- | --- | --- | --- |
| Owner's Coop credentials | `.env` locally (gitignored) | [The owner](domain-language.md#dl-owner) | Yes |
| Coop access and refresh tokens, [installation id](domain-language.md#dl-installation-id), chosen list, when the next refresh is due, whether a refresh was refused and whether the login has ended; until the next re-login, what version 0.4.0's email login kept ([security](security.md#secrets)) | Home Assistant config entry's data, on the Home Assistant that holds the login | Home Assistant integration | Yes |
| MCP token | Only its SHA-256 fingerprint, in the config entry's options; the token itself is shown once and never stored | Home Assistant integration | No |
| Read interval, receipt interval | The config entry's options | Home Assistant integration | No |
| Shared list items | Coop's shopping-list service; the hub holds the last read in memory, to check an item id, and never answers a tool from it; the to-do entity shows the last read until the next | Coop | Yes |
| Receipts | Coop; the hub holds in memory, until the integration reloads, up to 100 parsed receipts, every receipt summary it has read, and the last unparsed receipt; the Last receipt sensor shows the newest, and Home Assistant's history keeps it without its lines | Coop | Yes |
| Raw app traffic captures | Local capture folders (gitignored) | Capture tooling (owner's machine only) | Yes |
| Scrubbed API observations, specs, and docs | Tracked Markdown under `docs/` | This repo | No |
