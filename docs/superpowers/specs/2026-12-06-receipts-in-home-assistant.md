# Receipts in Home Assistant — design

**Status:** approved by the owner, 2026-12-06. **Issue:** #43. **Builds on:** the
[receipts spec](2026-12-05-receipts.md), whose reading, parsing and cache this uses unchanged, and the
[to-do entity spec](2026-12-06-home-assistant-to-do-entity.md#not-in-this-phase), which left receipt sensors for
later. **Serves:** [R-RECEIPT-1](../../requirements.md#r-receipt-1) (changed, below), [R-RECEIPT-2](../../requirements.md#r-receipt-2), [R-RECEIPT-3](../../requirements.md#r-receipt-3),
[R-ACCOUNT-1](../../requirements.md#r-account-1), and two new stories, R-RECEIPT-4 and R-RECEIPT-5 (below).

## Intent

Receipts reach agents only, through the MCP server. Assist, scripts and dashboards cannot see them, so "what did I
buy last time?" cannot be answered in Home Assistant (owner, 2026-12-06, #43).

## Requirements

- **R-RECEIPT-1, changed:** "an agent reads my latest 25 Coop receipts" becomes "an agent reads my latest 25 Coop
  receipts, or every receipt since a date"; the rest of the story stays.

- **R-RECEIPT-4** As the owner, a Home Assistant action returns my receipts — the latest 25, or every receipt
  since a date, or one receipt with its lines — so a script or Assist can answer what we bought.
- **R-RECEIPT-5** As the owner, a dashboard shows my last receipt — when, where, the total and what was bought —
  without the lines filling Home Assistant's history.

## The action: `coop_dk.get_receipts`

An action that only returns a response; nothing is polled.

| Called with | Returns | Requests to Coop |
|---|---|---|
| nothing | the latest 25 receipts: id, purchase time, store, total | one list page |
| `since` (a date) | every receipt bought on or after that day, newest first, and whether the walk reached the day | one list page per 25 receipts, 2 seconds apart, at most 10 pages |
| `receipt_id` | that receipt with its lines, or unparsed with no lines | none if it was parsed before; else one receipt page, and one list page if the id is not among those already read |

- `since` and `receipt_id` together are refused.
- A walk that stops at its 10-page cap says so; it never guesses the rest.
- Lines are given for one receipt at a time, never for a walk: a year of lines would be one request per receipt.
- The answer carries the same fields as the MCP tools, and no field R-RECEIPT-2 keeps out.

## The MCP tool: `list_receipts`

The tool takes an optional `since`, a date, and walks back exactly as the action does: the same pause, the same
10-page cap, and it says whether it reached the day. Without `since` it answers as it does now, the latest 25.

## The sensor: Last receipt

| Part | Value |
|---|---|
| State | the purchase time (a timestamp) |
| Attributes | store, total, number of lines, the lines (text, quantity, line total, discounts), and whether the receipt was parsed |
| History | the lines are left out of the recorder; store, total and time are kept |
| Unparsed receipt | time, store and total; no lines; parsed is false (R-RECEIPT-3) |

The sensor reads the first list page on its own schedule ([Owner's calls](#owners-calls), 1). When the newest
receipt is one it has not parsed, it reads that receipt's page once; a parsed receipt is cached and never read again.

## What protects the account

Unchanged from the [to-do entity spec](2026-12-06-home-assistant-to-do-entity.md#what-protects-the-account), with
these additions:

- Every receipt read goes through the hub's lock, one call to Coop at a time, with the list reads and the MCP tools.
- A walk pauses 2 seconds between pages and stops at 10 pages.
- Paging with the cursor was measured on 2026-12-06: four pages in a row, each answered at once
  ([research](../../research/2026-12-06-receipt-paging-static-read.md)).

## Decided in #43

- Receipt lines never enter the recorder's history.
- Matching a receipt against the shared list belongs to the assistant's skill, not to the integration: the two share
  no product number, only text, and a match in code would be guesswork.

## Owner's calls

1. **How often the sensor reads.** Answered: every 3 hours (owner, 2026-12-06). Recommended: every 3 hours, its own setting in the options, never below one
   hour: 8 list reads a day, plus one receipt page per new purchase. The other ways: on the list's hourly read
   (24 a day), or only when the refresh button is pressed.
2. **The refresh button.** Answered: the same button (owner, 2026-12-06). Recommended: the existing button also reads the last receipt. The other way: a
   second button for receipts.
3. **The MCP tool.** Answered: give `list_receipts` the same `since` in this phase (owner, 2026-12-06). Recommended: unchanged, still the latest 25; a `since` for agents is a later change. The other
   way: give `list_receipts` the same `since` in this phase.

## Verification

- Unit tests against the fake Coop: each way to call the action, the MCP tool with and without `since`, the refused combination, the walk's cap, the
  sensor's state and attributes, the lines left out of the recorder, an unparsed receipt, and the sensor reading a
  receipt page only for a new receipt.
- In the dev Home Assistant, on the owner's fresh yes and with the real Home Assistant's integration stopped: the
  action called from Developer tools, and the sensor on a dashboard.

## Not in this phase

- Comparing a receipt with the shared list
- A walk that reads lines
- Spending totals or statistics over time
