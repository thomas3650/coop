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
| Coop API client | Communication with Coop's remote configuration, token refresh, and shopping-list endpoints, plus [the scrubber](domain-language.md#dl-scrubber) | [Coop](domain-language.md#coop) | [D3](decisions.md#d3-one-public-repo-for-client-and-integration) |
| Home Assistant integration | Config flow, re-authenticate flow, polling coordinator, and to-do entity for the shared list; bundles the Coop API client at release | [Coop](domain-language.md#coop) and [This project](domain-language.md#this-project) | [D1](decisions.md#d1-never-delete-items-or-clear-indkøbte-varer), [D2](decisions.md#d2-phase-1-list-scope), [D3](decisions.md#d3-one-public-repo-for-client-and-integration) |
| Capture and release tooling | Exporting recorded app captures through [the scrubber](domain-language.md#dl-scrubber), offline repo gates, dev Home Assistant launch, and HACS zip packaging | [This project](domain-language.md#this-project) | [D6](decisions.md#d6-keep-custom-hacs-release-pipeline) |

## Contracts

Every border a part crosses: to another part, and to an outside service (Coop's endpoints, Home
Assistant). A change to a contract between two parts changes both sides in the same PR, or is
versioned.

| Between | How | Defined in |
| --- | --- | --- |
| Home Assistant integration → Coop API client | Python calls on the client's published interface; raw Coop payloads stay inside the client | The client's public interface |
| Coop API client → Coop services | HTTPS requests matching observed app traffic (remote configuration, token refresh, shopping list) | [`api.md`](api.md) |
| Home Assistant integration → Home Assistant | Home Assistant config entry, coordinator, and to-do entity interfaces | Home Assistant's integration contract |
| Capture tooling → Local capture files | Read-only export through [the scrubber](domain-language.md#dl-scrubber) into an empty output folder | [`api-standard.md`](api-standard.md#redaction) |

## Where data lives

| Data | Where | Owned by | Personal data |
| --- | --- | --- | --- |
| Owner's Coop credentials | `.env` locally (gitignored) | [The owner](domain-language.md#dl-owner) | Yes |
| Coop refresh token | Home Assistant config entry on [the owner's real Home Assistant](domain-language.md#dl-real-ha) | Home Assistant integration | Yes |
| Shared list items | Coop's shopping-list service (held in memory by Home Assistant between polls) | Coop | Yes |
| Raw app traffic captures | Local capture folders (gitignored) | Capture tooling (owner's machine only) | Yes |
| Scrubbed API observations, specs, and docs | Tracked Markdown under `docs/` | This repo | No |
