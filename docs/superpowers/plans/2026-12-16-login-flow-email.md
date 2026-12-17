# The email login: implementation plan

**Status:** built and released in 0.4.0; withdrawn in 0.4.1, since Coop's edge refuses Home Assistant on the login's pages ([the dev test](../../research/2026-12-16-email-login-capture.md#the-dev-test-on-2026-12-17)). What 0.4.1 keeps: a refused login stays refused across restarts and reloads.

> **For agentic workers:** dispatch the project's `implementer`, `task-reviewer` and `full-reviewer` from
> `.agents/agents/` ([way-of-working §5](../../way-of-working.md#5-agents-and-reviews)). Steps use checkbox
> (`- [ ]`) syntax; tick only steps actually performed.

**Goal:** The owner logs in by typing the email or phone in Home Assistant, approving MitID in their browser and
pasting one address. Home Assistant remembers the email or phone for re-logins, and after a refused refresh sends
nothing more to Coop until the owner logs in again, across restarts too. Today's paste-back login stays as the
fallback. Built only after capture 1 shows what the app's web view sends.

**Issue:** [#53](https://github.com/thomas3650/coop/issues/53).

**Spec:** [the login flow](../specs/2026-12-16-login-flow.md): [the login](../specs/2026-12-16-login-flow.md#the-login),
[capture 1](../specs/2026-12-16-login-flow.md#the-captures), and owner's calls 4 and 5. The silent re-login is the
next plan.

**Serves:** [R-SETUP-1](../../requirements.md#r-setup-1), [R-SETUP-3](../../requirements.md#r-setup-3),
[R-ACCOUNT-1](../../requirements.md#r-account-1), [R-ACCOUNT-2](../../requirements.md#r-account-2),
[R-ACCOUNT-3](../../requirements.md#r-account-3).

## Global constraints

- **Coop locking the owner's account is the failure that matters most.** It ranks above every task here.
- **No request to Coop** except Task 1's capture and Task 7's live check, each after the owner's fresh yes, with the
  real Home Assistant's integration stopped ([`AGENTS.md`, Live requests](../../../AGENTS.md#live-requests)).
- **Only what capture 1 shows.** The login page's calls, their order, headers and cookies come from the capture's
  research file. Nothing guessed; a call the capture did not show is not sent.
- **Stop on the unexpected.** Any answer the email login does not expect ends the attempt with no retry, and the
  owner gets the paste-back login.
- **Still no automatic login** in this plan: Home Assistant logs in only when the owner starts it.
- **Nothing secret or personal in logs, exception messages, fixtures or commits:** no token, code, cookie, pasted
  address, email or phone. Tests use made-up values.
- **Names** from [`domain-language.md`](../../domain-language.md); no doc outside `docs/superpowers/` names code.
- **Progress ledger:** `.superpowers/sdd/login-flow-email-ledger.md`, with a "Resume here" section after every
  task.

## Choices for the owner

Approving this plan approves these.

| Choice | Recommended | Why | The other way |
|---|---|---|---|
| Where the login's cookies live | **In memory, for one login only**, in a cookie jar of the login's own, dropped when it ends; except `oauth2_authentication_session` and the `id_token`, kept in the config entry like the refresh token and never logged (changed after capture 1, owner, 2026-12-16) | Home Assistant's shared web session never holds Coop's cookies; the silent re-login needs those two from the login before it, so keeping them now spares the owner one more login | Store none of them until the silent re-login |
| The field | **One field, "Email or phone"**, as the login page has | The same input the app takes | Two fields |
| The login page's user agent | **The web view's**, as capture 1 shows it, on the login page's calls only; the token and service calls keep the app's own | Each host sees the client it sees from the app | The app's own on every call |
| The refused login across restarts | **In this plan**: a refused refresh is kept in the config entry, so a restart or reload sends nothing until the owner logs in | It stands alone and stops a dead token being sent on every reload now | In the silent re-login's plan |

## Tasks

### Task 1: Capture 1 (needs the owner's yes)

What the app's web view sends from the authorize request to the redirect, by the
[rig](../../reverse-engineering.md) and its [supervised session](../../reverse-engineering.md#the-session-is-supervised).

- [x] **Step 1:** Ask the owner for the run. The owner stops the integration on the real Home Assistant.
- [x] **Step 2:** On the emulator, the owner logs the app out, if it is logged in, and logs in again with the email
  and MitID. Nothing else.
- [x] **Step 3:** Scrub the flows and read them by hand. Record per request: method, host, path, header names, the
  values that are not secret (user agent, origin, referer, content type), cookie names per host, where any
  anti-forgery token comes from, and whether a bot check, a CAPTCHA or a script challenge ran.
- [x] **Step 4:** Write `docs/research/2026-12-<dd>-email-step-capture.md` and its row in
  `docs/research/README.md`; add the login page's calls to [`api.md`](../../api.md) in the
  [standard](../../api-standard.md)'s shape.
- [ ] **Step 5:** The owner starts the real Home Assistant's integration again.

**Stop for the owner** if a bot check, a CAPTCHA or a script challenge ran, or if any value the login page needs is
made by its scripts in a way the capture cannot show. The email login is then dropped, as the spec says.

Done 2026-12-16: [the capture](../../research/2026-12-16-email-login-capture.md). No bot check. The owner left the
real Home Assistant's integration loaded but logged out, instead of stopped. The run also showed the app's
recovery from a refused refresh, so capture 2 is not run. Step 5 waits for the owner.

### Task 2: The fake Coop's login page

**Files:** modify `scripts/fake_coop.py`, `tests/test_fake_coop.py`.

- [x] **Step 1:** Write the failing tests: the authorize request redirects to the login page and sets the cookies
  capture 1 showed; the email call answers with the MitID hand-off only with those cookies and headers; the return
  after MitID redirects to the redirect address with a code only with the login's cookies; switches for a bot
  check, an unexpected status and an unexpected shape.
- [x] **Step 2:** Run. Expected: FAIL. Implement. Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 3: The email login in the client

**Files:** modify `packages/coop-client/src/coop_client/login.py`, `errors.py`, `__init__.py`; tests in
`packages/coop-client/tests/test_login.py`, `test_errors.py`, `test_package.py`.

- [x] **Step 1:** Write the failing tests against the fake:
  - starting the email login sends exactly capture 1's requests, in order, and answers with the MitID link;
  - the pasted address after MitID is checked as today (this login's own return address, with a
    `login_verifier`); finishing follows it with the login's cookies, reads the code from the redirect without
    loading it, checks the state and exchanges the code;
  - each unexpected answer is one new error, the email login is unavailable, and nothing is retried;
  - the cookies stay in the login's own jar, never in the caller's session; the login's result carries
    `oauth2_authentication_session` (its value and expiry) and the `id_token` for the caller to keep;
  - no message or log line carries the email, phone, a cookie, a code or a pasted address.
- [x] **Step 2:** Run. Expected: FAIL. Implement. Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 4: The email login in setup and re-login

**Files:** modify `custom_components/coop_dk/config_flow.py`, `const.py`, `strings.json`, `translations/en.json`,
`translations/da.json`; `tests/test_config_flow.py`.

- [x] **Step 1:** Write the failing tests:
  - setup asks for the email or phone, shows the MitID link and one paste field, and creates the entry with the
    email or phone, the session cookie and the `id_token` kept;
  - a re-login fills in the kept email or phone, and keeps the list and the MCP token;
  - when the email login is unavailable, the dialog offers today's paste-back login, which still works;
  - nothing personal is logged.
- [x] **Step 2:** Run. Expected: FAIL. Implement. Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 5: A refused login across restarts

**Files:** modify `custom_components/coop_dk/__init__.py`, `hub.py`; `tests/test_init.py`, `tests/test_hub.py`.

- [x] **Step 1:** Write the failing tests: after a refused refresh the entry records it; set up again, the hub sends
  nothing to Coop and the re-login is open; a re-login clears it.
- [x] **Step 2:** Run. Expected: FAIL. Implement. Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 6: Docs

Invoke `writing-coop-docs` first.

- [x] [`security.md`](../../security.md): the email or phone as personal data in the config entry; the typed email as
  an input from outside; the login's cookies; the never "nothing more is sent after a refused refresh".
- [x] [`domain-language.md`](../../domain-language.md): the **email login**; the **paste-back login** as its
  fallback; the one-time browser login's row updated to match.
- [x] [`architecture.md`](../../architecture.md): the client owns the email login.
- [x] [`README.md`](../../../README.md): the setup's steps.
- [x] Run `./scripts/check`.

### Task 7: The live check (needs the owner's yes)

Changed for this work (owner, 2026-12-16, "we test in prod, and fix it if there is a error. but only for this
session"): no dev Home Assistant run. The email login is released, the owner logs in with it on the real Home
Assistant, and any error gets a fix PR. Steps 1–3 below give way to that; step 4 stays.

- [ ] **Step 1:** Ask the owner for the run. The owner stops the integration on the real Home Assistant.
- [ ] **Step 2:** In the dev Home Assistant on the real Coop, the owner sets up the integration with the email and
  one paste. The list reads.
- [ ] **Step 3:** Remove the dev entry. The owner starts the real Home Assistant's integration again and logs in
  there with the email login. Record what happened in [`notes.md`](../../notes.md).
- [ ] **Step 4:** The bump step ([README](../../../README.md#commands)); mark the PR ready.

## Not in this plan

- The silent re-login: the next plan, right after this one; capture 1 showed what it sends.
- Login by member number.
- Home Assistant receiving the MitID result itself, with no paste.
