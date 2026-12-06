# Documentation map

The root [`README.md`](../README.md) is the public intro. Everything else lives here. One source
per fact: find the row before writing.

| Doc | Holds | Read it when | Update it when |
| --- | --- | --- | --- |
| [`../README.md`](../README.md) | What it is, what version 1 does, install, setup, the MCP token, connecting an agent, runnable commands and what they cost | First look at the repo | What a user sees or runs changes |
| [`../AGENTS.md`](../AGENTS.md) | Layout, commands, non-negotiable rules, live-request rules | Starting any work here | A hard rule, a command, or the layout changes |
| [`way-of-working.md`](way-of-working.md) | The flow per change, reviews, conventions, how docs are kept, names and boundaries | Doing non-trivial work | The process changes |
| [`requirements.md`](requirements.md) | What the repo must do and for whom: numbered user stories (`R-<AREA>-<n>`), the target state | Writing or reviewing a spec | A requirement is added, changed or removed, in the same PR |
| [`architecture.md`](architecture.md) | The parts, who owns what, the contracts across their borders (outside services too), where data lives | Before adding a part, a contract or a store of data | The cut changes: a part or a contract |
| [`security.md`](security.md) | The threat model: secrets, where it meets the outside, what it never does, the checks that keep it so, what to do when something is found | Starting a session (`AGENTS.md` includes it) | A secret, an input from outside, an outbound call, a security never or a check is added or changed, in the same PR |
| [`decisions.md`](decisions.md) | Lasting decisions (`D1`, `D2` …): decision, why, source, and deliberate differences from the hub | Asking why something is the way it is | A lasting decision is made: a new entry |
| [`notes.md`](notes.md) | The inbox: new learnings and what the owner said, dated, until each moves to its home; plus dates to renew | Starting a session (`AGENTS.md` includes it) | You learn something, or the owner corrects or steers you; move an entry out when it settles |
| [`domain-language.md`](domain-language.md) | The project's vocabulary: each word's meaning, Danish term, and what it is not | Before naming anything, or reading a spec | A new domain concept or a rename, in the same PR as the code |
| [`api.md`](api.md) | The Coop API as observed: hosts, bootstrap, one entry per endpoint (`A-<AREA>-<n>`), and **Unknowns** | Working on the Coop API client or reviewing a capture | A capture observes a new or changed endpoint, parameter, or response shape |
| [`api-standard.md`](api-standard.md) | The shape every `api.md` entry takes, redaction list, and review checklist | Adding or reviewing an `api.md` entry | The API documentation standard itself changes |
| [`reverse-engineering.md`](reverse-engineering.md) | How this project's capture rig differs from the owner's other reverse-engineered repos | Preparing or reviewing a capture | The capture rig or its rules change |
| [`releasing.md`](releasing.md) | PR titles, versioning, how a merge releases, and what differs from HA-NortecGo's release rules | Titling a PR or cutting a release | The release workflows change |
| [`skills/talking-to-home-assistant.md`](skills/talking-to-home-assistant.md) | This repo's facts for the `talking-to-home-assistant` skill: what the integration owns, the Coop MCP server as a live request, nevers, session rule, and dev Home Assistant | Before calling Home Assistant MCP tools or the Coop MCP server | The integration's Home Assistant boundaries or rules change |
| [`skills/examining-endpoints.md`](skills/examining-endpoints.md) | This repo's facts for the `examining-endpoints` skill: Coop hosts, call costs, sources, scrubber, and calls never sent | Before inspecting or calling any Coop endpoint | Coop hosts, API sources, or live-request rules change |
| [`research/README.md`](research/README.md) | Dated snapshots of what a live request or experiment showed | Checking measured evidence from captures or experiments | Adding a new dated research file |
| [`superpowers/specs/`](superpowers/specs/) | Design specs, one per phase or change; snapshots | Before changing a designed area | Never after merge (except "Not in this phase" while a phase is underway) |
| [`superpowers/plans/`](superpowers/plans/) | Implementation plans, one per phase or change; snapshots | Executing or reviewing a plan | Tick checkboxes while underway; never after merge |
