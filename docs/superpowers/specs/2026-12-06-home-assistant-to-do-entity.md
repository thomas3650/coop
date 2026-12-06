# The shared list in Home Assistant — design

**Status:** draft; the owner's three calls and the UI answered 2026-12-06. **Builds on:** the
[Home Assistant and MCP server spec](2026-12-05-home-assistant-and-mcp-server.md#later-home-assistant-entities), whose
hub, login and client this uses unchanged, and the [phase 1 spec](2026-10-20-coop-shopping-list-design.md#4-the-home-assistant-integration),
whose entity design this carries forward. **Serves:** [R-LIST-1](../../requirements.md#r-list-1)–[R-LIST-7](../../requirements.md#r-list-7),
[R-ACCOUNT-1](../../requirements.md#r-account-1), [R-ACCOUNT-2](../../requirements.md#r-account-2).
**Decision kept:** [D1](../../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer), for this version
([Owner's calls](#owners-calls)).

## Intent

Version 1 gives the shared list to agents only. The owner now wants the family to see the list in Home Assistant and
change it there (owner, 2026-12-06): see what is on it, add an item, and take an item off.

## UI options

**Chosen: Home Assistant's own To-do list card** (owner, 2026-12-06). It needs nothing beyond this spec's entity,
so no requirement changes. The options were laid out first, so that what a card is missing could be added or a
requirement changed; the comparison stays below. Every option shows a Home Assistant **to-do list entity**, except
the last.

### Home Assistant's own

| UI | What it gives |
|---|---|
| The **To-do lists** dashboard in the sidebar | Every to-do entity, with no setup. The Coop list shows up there by itself. |
| The **To-do list card** on any dashboard | A text box to add an item, a tick box per item, the open items and the completed ones in two sections. Options: hide the completed section, hide the add box, sort alphabetically, and make a tap tick the item instead of opening the edit dialog. |
| The mobile app | The same dashboards. |

The built-in card shows only what the entity supports: an entity with no delete support gets no delete and no
"clear completed items". It needs nothing beyond this spec's entity.

### Community cards

Four were read on 2026-12-06: the README and, where it mattered, the source.

| Card | What it is | What it needs from the entity, beyond this spec |
|---|---|---|
| [Todo Swipe Card](https://github.com/nutteloost/todo-swipe-card) (HACS default, MIT, v3.6.0) | Several to-do lists in one card, swiped between; search, a `+` add button, show or hide completed, drag to reorder where supported. No quantities. | Nothing for adding and ticking. Its edit dialog sends the name back on save, accepted while unchanged (below). Its delete in that dialog, and its clear-completed menu (hidden by default), need delete. |
| [Todo List Card](https://github.com/agoberg85/home-assistant-todo-card) (custom repository, ISC, v1.8.0) | A task card with a **shopping mode**: quantity and a link per item, tags, subtasks, search, quick-add. | Its shopping mode keeps quantity, tags and subtasks as JSON in the item's **description**: the entity would have to store a description, which Coop has no field for. Its per-item delete cannot be hidden: needs delete. |
| [Shopping List Card](https://github.com/eyalgal/ha-shopping-list-card) (MIT, v3.3.0) | Tappable product tiles, or a catalogue with categories and search: tap to add, tap again to take off, with quantities and a 10-second undo. Shows open items only. | Taking an item off **deletes** it: needs delete, and changes [D1](../../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer). Quantity is written into the item's **name**, as `Milk (2)`: needs rename, or the entity mapping Coop's quantity to and from the name. |
| [Shopping List Manager Card](https://github.com/thekiwismarthome/shopping-list-manager-card) (MIT) | A full grocery manager: product catalogue, categories, loyalty cards, its own lists. | Does not show a to-do entity: it needs its own integration and keeps its own list. Out of reach without a second copy of the Coop list. |

None of the community cards checks whether the entity supports delete before offering it; the built-in card does. A
community card is the owner's own install on the dashboard; this integration ships none and depends on none.

## The to-do entity

One entity for the shared list, on the existing hub.

| In Home Assistant | In Coop |
|---|---|
| An open item (`needs_action`) | an item on the list |
| A completed item | an item in [Indkøbte varer](../../domain-language.md#dl-indkobte-varer) |
| Add an item (the text box) | add the item, quantity 1, the text as its name: the same call as the MCP `add_item` |
| Tick an item | [mark as shopped](../../domain-language.md#dl-mark-as-shopped) |
| Untick a completed item | [put back](../../domain-language.md#dl-put-back) |
| Rename an item | refused with a Home Assistant error; nothing is sent. An update that carries the item's own name back unchanged is not a rename: only its tick is applied. |
| Delete an item, clear completed items | not offered; refused with a Home Assistant error if called anyway (below) |
| Reorder | not offered; the order is Coop's |

- An item with a quantity above 1 shows it read-only in its description, as `Antal: N`. Editing the description is
  refused, as renaming is.
- **Taking an item off the list is ticking it.** The item leaves the open items and lands in Indkøbte varer, exactly
  as ticking it in the app does, and can be put back. Nothing is deleted
  ([R-LIST-6](../../requirements.md#r-list-6)).
- **Home Assistant's delete path.** Assist's built-in "remove from list" intent calls an entity's delete without
  checking that it supports delete. So the entity also **refuses a delete** with a Home Assistant error, pinned by a
  test; nothing reaches Coop. So the list may be exposed to Assist: adding and ticking by voice work, and the
  README says so.

## Reading and freshness

- **A data coordinator on the hub** reads the list **once an hour** ([R-LIST-7](../../requirements.md#r-list-7)),
  and at setup. The interval is a setting in the options, never below 15 minutes.
- **A refresh button entity** reads it at once: the to-do card has no refresh control of its own.
- **After each write** from Home Assistant, the hub reads the list again, so the card is right at once.
- **The MCP tools feed it too.** Every MCP read and write already reads the list; the coordinator takes that
  answer, so an agent's change shows on the dashboard with no extra call.
- The family's changes in the app show at the next hourly read or on the refresh button.

## What protects the account

Unchanged from the [version 1 spec](2026-12-05-home-assistant-and-mcp-server.md#what-protects-the-account), with
these additions:

- The coordinator's reads go through the hub's lock, one call to Coop at a time, together with the MCP tools.
- **A refused refresh** stops the coordinator and starts re-authentication; it never logs in on its own.
- **A temporary failure** or rate limiting marks the entities unavailable until the next read: the next hourly one,
  or the refresh button. Nothing is retried sooner on its own.
- At the default interval the entity adds 24 list reads a day, the same call the app makes when the list opens.

## Owner's calls

Answered by the owner, 2026-12-06: **1** removing is ticking, for this version; **2** once an hour, as R-LIST-7;
**3** Assist allowed. The questions as they were put:

1. **"Remove": tick or delete?** Recommended: removing is ticking, as above. D1 stays; nothing the family wrote
   is lost, and a tick by mistake costs one untick. The other way: Home Assistant deletes for real, with the
   captured delete call ([`api.md`](../../api.md#delete-v1shopping-listslistiditemsitemid)). That supersedes D1
   and R-LIST-6 with a new decision, and the card's delete and "clear completed items" would then delete for the
   whole family, with no undo.
2. **The interval.** Recommended: once an hour, as R-LIST-7, with the refresh button. Shorter means more calls on
   the owner's account.
3. **Assist (voice).** With the entity exposed to Assist, "add milk to Coop" works by voice, and so does ticking
   an item. Recommended: allowed, since a delete is refused anyway. The other way: the README tells the owner to
   leave it unexposed, as the version 1 spec said.

## Verification

- Unit tests against the mock Coop: the item mapping, each refused action, the coordinator's interval, a failed read and
  re-authentication, and an MCP write updating the entity.
- In the dev Home Assistant, on the owner's fresh yes and with the real Home Assistant's integration stopped: add,
  tick, untick and refresh through the card, seen in the Coop app.

## Not in this phase

- Receipt sensors
- Product search, quantity editing, renaming, reordering, more than one list
- A custom card
- A re-read when someone arrives home, or any other event
