# The shared list in Home Assistant — implementation plan

> **For agentic workers:** dispatch the project's `implementer`, `task-reviewer` and `full-reviewer` from
> `.agents/agents/` ([way-of-working §5](../../way-of-working.md#5-agents-and-reviews)). Steps use checkbox
> (`- [ ]`) syntax; tick only steps actually performed.

**Goal:** The shared list shows in Home Assistant's To-do lists dashboard and its To-do list card. The family adds
an item, ticks it (marks it as shopped) and unticks it (puts it back) there. The list is read once an hour, on a
refresh button, after each change, and whenever an MCP tool reads it. Proven offline against the fake Coop, then
once in the dev Home Assistant against the real Coop on the owner's yes.

**Issue:** [#29](https://github.com/thomas3650/coop/issues/29). **PR:** [#42](https://github.com/thomas3650/coop/pull/42).

**Spec:** [the shared list in Home Assistant](../specs/2026-12-06-home-assistant-to-do-entity.md), approved by the
owner 2026-12-06, with the built-in To-do list card as the UI.

**Serves:** [R-LIST-1](../../requirements.md#r-list-1)–[R-LIST-7](../../requirements.md#r-list-7),
[R-ACCOUNT-1](../../requirements.md#r-account-1), [R-ACCOUNT-2](../../requirements.md#r-account-2), and a new
R-LIST-8 for Assist (Task 7).

## Global constraints

- **Coop locking the owner's account is the failure that matters most.** It ranks above every task here.
- **No request to Coop** except Task 8's dev Home Assistant run, and only after the owner's fresh yes, with the
  integration on the owner's real Home Assistant stopped ([`AGENTS.md`, Live requests](../../../AGENTS.md#live-requests)).
- **The client does not change.** Everything goes through the hub; the hub stays the only caller of the client.
- **One call to Coop at a time,** through the hub's lock, for the coordinator, the button, the entity and the MCP
  tools together.
- **Nothing is deleted** ([D1](../../decisions.md#d1-never-delete-items-or-clear-indkøbte-varer)): the entity does
  not advertise delete, and refuses a delete if one is called anyway.
- **Nothing is retried sooner than the next read.** A failed read leaves the entities unavailable until the next
  hourly read or a press of the refresh button.
- **Unit tests use the fake Coop or a fake hub;** never the real Coop.
- **Nothing secret in logs, exception messages, test fixtures or commits.** Tests use made-up items.
- **Names** from [`domain-language.md`](../../domain-language.md); no doc outside `docs/superpowers/` names code.
- **Progress ledger:** `.superpowers/sdd/to-do-entity-ledger.md`, with a "Resume here" section after every task.

## Choices for the owner

Approving this plan approves these.

| Choice | Recommended | Why | The other way |
|---|---|---|---|
| The entities' names | **"Coop Shared list"** (the to-do entity) and **"Coop Refresh list"** (the button), on one Home Assistant device named "Coop"; Danish names in the Danish translation | One device groups them; the names say what they are on the To-do lists dashboard | The list's own name from Coop: a household name in Home Assistant, and it changes if the family renames the list |
| The interval setting | **A number of minutes in the options, 60 by default, 15 at the least** | R-LIST-7 says hourly; 15 minutes keeps the account's calls modest even at the lowest | No setting: always hourly |
| The refresh button pressed many times | **Home Assistant's own cool-down for a requested refresh**: presses within 10 seconds of a read share it | No extra code, and a run of presses cannot become a run of calls | Every press reads |

## Architecture

- **Where it lives:** `custom_components/coop_dk/`. New modules: `coordinator.py`, `entity.py` (the shared device),
  `todo.py`, `button.py`. Changed: `hub.py`, `__init__.py`, `config_flow.py` (the interval option), `const.py`,
  `strings.json` and the two translations.
- **The coordinator** is a `DataUpdateCoordinator[list[Item]]`. Its update reads the list through the hub; a
  `LoginNeeded` becomes `ConfigEntryAuthFailed`, any other hub or client error `UpdateFailed`. Its interval is the
  option's, read at setup.
- **The hub tells a listener** each time it has read the list, with the items. The coordinator listens and sets
  its data from an MCP read or write with no call of its own. During its own update it ignores the notice and
  returns the items instead.
- **One read at setup.** The coordinator's first refresh runs at setup with `async_refresh`, not
  `async_config_entry_first_refresh`: the latter raises `ConfigEntryNotReady` on a failure, and Home Assistant then
  retries the setup on its own. A failed first read leaves the entry set up and the entities unavailable until the
  next read.
- **The to-do entity** maps an item to a `TodoItem`: `uid` the item id as text, `summary` the name, `status`
  `needs_action` or `completed`, `description` `Antal: N` when the amount is above 1. It advertises
  `CREATE_TODO_ITEM | UPDATE_TODO_ITEM`. Create calls the hub's bulk add with one name. Update compares with the
  item as last read: a changed status marks as shopped or puts back; a changed summary or description raises a
  translated `ServiceValidationError` and sends nothing; nothing changed sends nothing. Delete and move raise a
  translated `ServiceValidationError`. Each write's own read updates the coordinator through the listener.
- **The refresh button** calls the coordinator's `async_request_refresh`.

## Tasks

### Task 1: The hub tells a listener about each read

**Files:** `custom_components/coop_dk/hub.py`, `tests/test_hub.py`.

- [x] **Step 1:** Write the failing tests: a listener added to the hub gets the items after `get_list`, after
  `add_items`, after `mark_as_shopped` and after `put_back`; a removed listener gets nothing; a listener that raises
  does not break the operation; no read, no notice.
- [x] **Step 2:** Run `uv run pytest tests/test_hub.py`. Expected: FAIL.
- [x] **Step 3:** Implement: `add_list_listener(callback) -> remove`, called from the hub's one read.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 2: The coordinator and the interval option

**Files:** `coordinator.py`, `__init__.py`, `const.py`, `config_flow.py`, `strings.json`, `translations/*.json`,
`tests/test_coordinator.py`, `tests/test_config_flow.py`, `tests/test_init.py`.

- [x] **Step 1:** Write the failing tests, against a fake hub:
  - the interval is the option's minutes, 60 with no option set;
  - an update returns the hub's items; `LoginNeeded` starts re-authentication; any other `HubError` or
    `CoopError` makes the update fail, and nothing is retried before the next interval;
  - an MCP read through the hub sets the coordinator's data and notifies listeners, with no extra hub call;
  - the options menu gains "Read interval": 15 to 1440 minutes, refused outside, saved, and the entry reloads;
  - setting up the entry against the fake Coop makes exactly one list read; unloading removes the listener.
- [x] **Step 2:** Run. Expected: FAIL.
- [x] **Step 3:** Implement. Forward the entry to the `todo` and `button` platforms; keep the coordinator on the
  entry's runtime data beside the hub.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 3: The to-do entity, reading

**Files:** `entity.py`, `todo.py`, `strings.json`, `translations/*.json`, `tests/test_todo.py`.

- [x] **Step 1:** Write the failing tests: one `todo` entity on the device "Coop"; open items `needs_action`,
  Indkøbte varer `completed`, in Coop's order; `Antal: N` for an amount above 1 (a whole float shown as a whole
  number), none for 1; supported features exactly create and update; unavailable after a failed update, available
  again after the next good one.
- [x] **Step 2:** Run. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 4: The to-do entity, writing

**Files:** `todo.py`, `strings.json`, `translations/*.json`, `tests/test_todo.py`.

- [x] **Step 1:** Write the failing tests through Home Assistant's own `todo.*` services, against the fake Coop:
  - `todo.add_item` adds the item with quantity 1 in one bulk add, and the entity shows it after;
  - `todo.update_item` with `status: completed` marks as shopped; back to `needs_action` puts back; the entity
    shows the change without waiting for the interval;
  - an update that sends the item's own name and status back unchanged sends nothing to Coop;
  - a rename, or a changed description, is refused with the translated error, and nothing is sent;
  - `todo.remove_item` and `todo.remove_completed_items` are refused, and nothing is sent; Assist's remove intent
    calls the entity's delete directly, so the entity's delete method is called directly too and refuses;
  - an item no longer on the list is refused with the hub's message;
  - with re-authentication pending, a write raises Home Assistant's error and sends nothing.
- [x] **Step 2:** Run. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 5: The refresh button

**Files:** `button.py`, `strings.json`, `translations/*.json`, `tests/test_button.py`.

- [x] **Step 1:** Write the failing tests: one `button` entity on the device "Coop"; a press reads the list once;
  two presses within the cool-down read it once.
- [x] **Step 2:** Run. Expected: FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 6: MCP and the entity together

**Files:** `tests/test_mcp.py`.

- [x] **Step 1:** Write the failing tests against the fake Coop: an MCP `add_item` and an MCP `mark_as_shopped`
  show on the to-do entity at once, with no read beyond the tool's own; an MCP call while the coordinator is
  updating waits for it (one call to Coop at a time).
- [x] **Step 2:** Run. Expected: FAIL, or PASS if Tasks 1–2 already cover it; then the test stays as the pin.
- [x] **Step 3:** Fix what fails.
- [x] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit, push.

### Task 7: Docs

- [x] **Step 1:** `requirements.md`: add R-LIST-8 — as a family member, I add an item or tick it by voice through
  Assist, and a voice request to remove an item changes nothing.
- [x] **Step 2:** `README.md`: what the integration now does in Home Assistant; adding the To-do list card; the
  refresh button; the read interval option; Assist may be exposed, and removing by voice is refused; taking an
  item off is ticking it.
- [x] **Step 3:** `architecture.md`: the coordinator, the entities and the hub's listener, in behaviour terms.
  `domain-language.md`: rows for the to-do entity, the refresh button and the read interval, if not there.
- [x] **Step 4:** Spec: tick "Not in this phase" as needed. `./scripts/check`. Commit, push.

### Task 8: The dev Home Assistant check (needs the owner's yes)

- [ ] **Step 1:** Ask the owner, fresh: stop the integration on the real Home Assistant; then yes to a dev Home
  Assistant run against the real Coop.
- [ ] **Step 2:** In the dev Home Assistant, through Chrome: the To-do lists dashboard shows the list; add the
  To-do list card; add one test item, tick it, untick it, press refresh. The owner checks each step in the Coop
  app, then deletes the test item there.
- [ ] **Step 3:** Record what was seen in `docs/notes.md`, without any item from the family's list. Stop the dev
  Home Assistant.

### Task 9: Review and release

- [x] **Step 1:** `full-reviewer` over the branch; fix rounds until it is ready.
- [x] **Step 2:** The bump step for `feat:` (version 0.2.0) with the changelog entry.
- [ ] **Step 3:** Update the PR description, mark it ready, tell the owner.
