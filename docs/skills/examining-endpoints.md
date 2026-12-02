# Examining endpoints: this repo's facts

## The service

The Danish Coop app API (undocumented). Default [remote configuration](../domain-language.md#dl-remote-configuration) base host is `https://api.coopdk.lobyco.net/`; login (`oidc.configuration`) and shopping-list (`shoppingListV2.baseUrl`) hosts are read from the remote configuration ([`api.md`](../api.md#hosts-and-the-remote-configuration)).

## What a call can cost

Worst first:

1. **Account lock** — Coop refusing the owner's login ([R-ACCOUNT-1](../requirements.md#r-account-1)). Ranks above every feature.
2. **Part of a login** — uses the owner's Coop session and risks conflicting with another active session ([R-ACCOUNT-2](../requirements.md#r-account-2)).
3. **Changes the shared list** — modifies the family's real shopping list.
4. **Reads only** — still sends a request on the owner's login or to Coop's remote-configuration host.

[`api-standard.md`](../api-standard.md) defines the three entry labels (**reads only**, **changes the shared list**, **part of a login**). A GET is not proof that nothing changed.

## Sources

Cheapest first; stop at the first source that answers the question. When sources disagree on an API fact, **measured beats inferred** ([`api-standard.md`](../api-standard.md#status-markers)):

1. **API reference** (cost: nothing) — [`api.md`](../api.md): one entry per endpoint, each claim **measured** or **inferred**, plus **Unknowns**.
2. **Captured payloads** (cost: nothing) — [`research/README.md`](../research/README.md): dated, scrubbed, and trimmed; replayed by the offline test suite.
3. **Decompiled app** (cost: nothing) — gitignored `decompiled/` folder (or outside the repo, as the app version's static-read file in [`research/README.md`](../research/README.md) records); never committed. Everything read there is **inferred**, never measured. Cite as `"inferred from app <version>"` in [`api.md`](../api.md) — never by decompiled class name (class names stay in the research file).
4. **The wire** (cost: a Coop session on the owner's login) — **fresh ask first**, every time ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)). Capture rig: [`reverse-engineering.md`](../reverse-engineering.md). Only normal app usage is recorded: no probing variations, no replayed or stale tokens, no hand-crafted requests, and no provoked errors. Unanswered questions stay in **Unknowns** in [`api.md`](../api.md).

## What else holds the account

The Coop integration on [the owner's real Home Assistant](../domain-language.md#dl-real-ha), or a dev Home Assistant pointed at the real Coop. Stop the integration on the owner's real Home Assistant first — on the owner's yes, through `talking-to-home-assistant` ([`talking-to-home-assistant.md`](talking-to-home-assistant.md#one-session-at-a-time)) — before any capture, live test run, or dev Home Assistant session on the real Coop.

## Request rate

No hand-crafted probing or bursts; captures record normal app usage only ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)), and the integration polls once an hour plus manual refresh ([R-LIST-7](../requirements.md#r-list-7)).

## The client's session class

None yet (no HTTP client session exists before [the capture](../domain-language.md#dl-capture)). Per [R-REPO-4](../requirements.md#r-repo-4), docs do not name this repo's classes or source paths; see [`architecture.md`](../architecture.md) for where the client lives.

## The scrub function

Every captured flow passes through [the scrubber](../domain-language.md#dl-scrubber) in the Coop API client library and is then read by hand against [the redaction list](../api-standard.md#redaction) before anything derived from it is committed. Per [R-REPO-4](../requirements.md#r-repo-4), source paths and function names are omitted here.

## The calls never sent

- **Deleting an item from the shared list** and **clearing Indkøbte varer / complete-all:** never built and never sent ([R-LIST-6](../requirements.md#r-list-6), [D1](../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer)).
- **Probed variations, replayed or stale tokens, hand-crafted requests, or provoked errors:** never sent; unanswered questions stay in [`api.md`](../api.md)'s **Unknowns** ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)).

## Costly calls authorised in advance

None. Every live request requires a fresh ask of the owner for that one run, stating what will be sent, how many requests, and which are part of a login ([`AGENTS.md`, Live requests](../../AGENTS.md#live-requests)).

## The check for docs/api.md

Run the full offline gate suite ([`AGENTS.md`, Commands](../../AGENTS.md#commands)) to verify links, doc hygiene ([R-REPO-4](../requirements.md#r-repo-4)), and tests, plus pre-commit (`gitleaks` secret scan). Every endpoint entry must follow [`api-standard.md`](../api-standard.md), mark claims **measured** or **inferred**, cite the decompiled app by version rather than class name, record wire findings in a dated file under [`research/README.md`](../research/README.md), and remove answered items from **Unknowns**.
