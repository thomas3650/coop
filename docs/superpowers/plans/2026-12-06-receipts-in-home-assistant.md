# Receipts in Home Assistant — implementation plan

> **For agentic workers:** dispatch the project's `implementer`, `task-reviewer` and `full-reviewer` from
> `.agents/agents/` ([way-of-working §5](../../way-of-working.md#5-agents-and-reviews)). Steps use checkbox
> (`- [ ]`) syntax; tick only steps actually performed.

**Goal:** Receipts reach Home Assistant: a `coop_dk.get_receipts` action (the latest 25, every receipt since a date,
or one receipt with its lines), a Last receipt sensor read every 3 hours and on the refresh button, and a `since` for
the MCP `list_receipts` tool. Proven offline against the fake Coop, then once in the dev Home Assistant against the
real Coop on the owner's yes.

**Issue:** [#43](https://github.com/thomas3650/coop/issues/43).

**Spec:** [receipts in Home Assistant](../specs/2026-12-06-receipts-in-home-assistant.md), approved by the owner
2026-12-06.

**Serves:** [R-RECEIPT-1](../../requirements.md#r-receipt-1) (changed), [R-RECEIPT-2](../../requirements.md#r-receipt-2),
[R-RECEIPT-3](../../requirements.md#r-receipt-3), new R-RECEIPT-4 and R-RECEIPT-5,
[R-ACCOUNT-1](../../requirements.md#r-account-1).

**Done before this plan:** the client pages the receipt list with the cursor and walks back to a date with a 10-page
cap and a 2-second pause (commit `0e9c37d`, measured live 2026-12-06).

## Global constraints

- **Coop locking the owner's account is the failure that matters most.** It ranks above every task here.
- **No request to Coop** except Task 8's dev Home Assistant run, and only after the owner's fresh yes, with the
  integration on the owner's real Home Assistant stopped ([`AGENTS.md`, Live requests](../../../AGENTS.md#live-requests)).
- **The hub stays the only caller of the client,** and every receipt read goes through its lock, one call to Coop at
  a time.
- **A walk never reads a receipt's page.** Lines come for one receipt at a time.
- **Receipt lines never reach the recorder** (spec, Decided in #43).
- **Nothing is retried sooner than the next read.** A failed read leaves the sensor unavailable until the next
  3-hourly read or a press of the refresh button.
- **Unit tests use the fake Coop or a fake hub;** never the real Coop. Made-up receipts only.
- **Nothing secret in logs, exception messages, test fixtures or commits.**
- **Names** from [`domain-language.md`](../../domain-language.md); no doc outside `docs/superpowers/` names code.
- **Progress ledger:** `.superpowers/sdd/receipts-ledger.md`, with a "Resume here" section after every task.

## Choices for the owner

Approving this plan approves these.

| Choice | Recommended | Why | The other way |
|---|---|---|---|
| The sensor's name | **"Coop Last receipt"** on the existing "Coop" device; Danish "Seneste kvittering" | One device groups the list, the button and the receipt | A store-named sensor: household data in an entity name |
| `since` | **A date, `YYYY-MM-DD`, read as midnight in Copenhagen** | The purchase times are Copenhagen time; a date is what a person says | A date and time |
| The receipt interval option | **Hours in the options, 3 by default, 1 at the least** | Matches the owner's call; an hour keeps the account's calls modest | Minutes, as the list's option |
| The button's name | **Unchanged, "Coop Refresh list"**, now reading the receipt too | Renaming changes the entity id the owner's dashboard uses | "Coop Refresh" |

## Architecture

- **The hub** gains `list_receipts_since(since)`, which walks through the client under the lock and adds every
  summary it saw to the summaries it already keeps, so `get_receipt` finds an id from a walk; and
  `last_receipt()`, which reads the first page and returns the newest receipt through `get_receipt` (cached when
  parsed), or None when there is none. A walk holds the lock for its whole length, at most about 20 seconds.
- **The receipt coordinator** is a second `DataUpdateCoordinator`, interval from the new option, reading
  `last_receipt()`. A `LoginNeeded` becomes `ConfigEntryAuthFailed`, any other error `UpdateFailed`, as the list's.
- **The sensor** has device class timestamp, state the purchase time, and the attributes of the spec.
  `_unrecorded_attributes` names the lines.
- **The button** requests a refresh of both coordinators.
- **The action** is registered in `async_setup` with `SupportsResponse.ONLY`, takes the one config entry's hub, and
  answers with the same dictionaries the MCP tools build. `services.yaml` and the translations describe its fields.
- **The MCP tool** `list_receipts` takes an optional `since` with the same date pattern; its answer adds `complete`
  when `since` was given.

## Tasks

### Task 1: The hub walks back and finds the last receipt

**Files:** `custom_components/coop_dk/hub.py`, `tests/test_hub.py`.

- [x] **Step 1:** Failing tests: a walk returns the receipts since the date and whether it was complete; an id from a
  walk's second page is found by `get_receipt` with no new list read; `last_receipt()` returns the newest receipt,
  parsed, and reads its page only once across two calls; an empty list gives None; a walk and a list read never
  overlap.
- [x] **Step 2:** Run `uv run pytest tests/test_hub.py`. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 2: The MCP tool takes `since`

**Files:** `custom_components/coop_dk/tools.py`, `tests/test_mcp.py`.

- [x] **Step 1:** Failing tests: `list_receipts` without arguments answers as before; with `since` it answers the
  receipts since that day and `complete`; a `since` of another shape, a date in the future, or an extra field is
  refused before any call to Coop.
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** Implement, with the tool's description saying a walk is capped at 250 receipts.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 3: The receipt interval option

**Files:** `custom_components/coop_dk/const.py`, `config_flow.py`, `strings.json`, `translations/`, `tests/test_config_flow.py`.

- [x] **Step 1:** Failing tests: the options form shows the receipt interval, 3 by default; 1 is accepted, 0 refused.
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 4: The receipt coordinator and the Last receipt sensor

**Files:** `custom_components/coop_dk/coordinator.py`, `sensor.py` (new), `__init__.py`, `strings.json`,
`translations/`, `tests/test_sensor.py` (new).

- [x] **Step 1:** Failing tests: the sensor's state is the purchase time and its attributes match a parsed receipt;
  an unparsed receipt has no lines and parsed false; the lines are in `_unrecorded_attributes`; the interval follows
  the option; a failed read makes the sensor unavailable; a refused login starts re-authentication.
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** Implement, and add the sensor platform.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 5: The refresh button reads the receipt too

**Files:** `custom_components/coop_dk/button.py`, its tests.

- [x] **Step 1:** Failing test: a press asks both coordinators to refresh.
- [x] **Step 2:** Run it. Expected: FAIL.
- [x] **Step 3:** Implement, and update the module's docstring.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 6: The `coop_dk.get_receipts` action

**Files:** `custom_components/coop_dk/__init__.py` or `services.py` (new), `services.yaml` (new), `strings.json`,
`translations/`, `tests/test_services.py` (new).

- [x] **Step 1:** Failing tests: no fields gives the latest 25; `since` gives the walk and `complete`; `receipt_id`
  gives the receipt with its lines; `since` with `receipt_id` is refused; a bad id is refused before any call; the
  answer has no field R-RECEIPT-2 keeps out.
- [x] **Step 2:** Run them. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run `./scripts/check`. Expected: PASS. Commit.

### Task 7: Docs

**Files:** `docs/requirements.md`, `README.md`, `CHANGELOG.md`, `docs/decisions.md`, `docs/domain-language.md`,
`docs/architecture.md` if a contract changed, `docs/notes.md`.

- [x] **Step 1:** R-RECEIPT-1 changed, R-RECEIPT-4 and R-RECEIPT-5 added.
- [x] **Step 2:** README: the sensor, the action, the option, the tool's `since`, and how many requests each makes.
- [x] **Step 3:** CHANGELOG, under *Unreleased*, *Added*: the action, the sensor, the option, `since` for the tool,
  and the button now reading the receipt.
- [x] **Step 4:** A decision entry: lines never enter the recorder, and matching a receipt with the list is the
  assistant's job.
- [x] **Step 5:** Run `./scripts/check` and the doc tests. Expected: PASS. Commit.

### Task 8: Seen working

- [x] **Step 1:** The `full-reviewer` reads the whole branch; fix rounds until it says ready.
- [ ] **Step 2:** On the owner's fresh yes, with the real Home Assistant's integration stopped: in the dev Home
  Assistant against the real Coop, call the action three ways from Developer tools, see the sensor on a dashboard,
  press the button.
- [ ] **Step 3:** Mark the PR ready and tell the owner.
