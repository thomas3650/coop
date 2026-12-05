# Plan 2A — The Coop login: implementation plan

> **For agentic workers:** dispatch the project's `implementer`, `task-reviewer` and `full-reviewer` from
> `.agents/agents/` ([way-of-working §5](../../way-of-working.md#5-agents-and-reviews)). Steps use checkbox
> (`- [ ]`) syntax; tick only steps actually performed.

**Goal:** The Coop client logs in the way the owner will in Home Assistant, and keeps the session alive: it
fetches the remote configuration, builds the login link, takes the address the browser ends on, exchanges the
code, and refreshes without ever reusing a refresh token. Proven offline against a fake Coop, then once against
the real Coop with the owner's MitID.

**Issue:** [#25](https://github.com/thomas3650/coop/issues/25). The shopping-list calls are
[#26](https://github.com/thomas3650/coop/issues/26), in a later plan. The owner put the login first (2026-12-05).

**Spec:** [phase 1 spec §3](../specs/2026-10-20-coop-shopping-list-design.md#3-the-coop-client), with what
[the first capture](../../research/2026-12-05-first-capture.md) measured: the
[remote configuration](../../api.md#get-appconfigv1appconfiguration), the
[authorize request](../../api.md#get-oauth2auth), the [code exchange](../../api.md#post-oauth2token) and the
refresh ([A-AUTH-3](../../api.md#a-auth-3), inferred).

**Serves:** [R-SETUP-1](../../requirements.md#r-setup-1), [R-ACCOUNT-1](../../requirements.md#r-account-1),
[R-ACCOUNT-2](../../requirements.md#r-account-2), [R-ACCOUNT-3](../../requirements.md#r-account-3).

## Global constraints

- **Coop locking the owner's account is the failure that matters most.** It ranks above every task here.
- **No request to Coop** except Task 6's live login, and only after the owner's fresh yes, with no other Coop
  session of this project running ([`AGENTS.md`, Live requests](../../../AGENTS.md#live-requests)).
- **Never log in again on its own.** No code path starts a login after an error; a refused refresh ends with an
  error the caller shows the owner.
- **A refresh token is use-once.** Every new one is handed to the caller, which stores it, before the client sends
  another request. Two refreshes never run at once.
- **An unrecognised error is a temporary failure,** never a reason to log in again.
- **Nothing secret in logs, exception messages, test fixtures or commits:** no token, code, verifier,
  installation id or pasted address. Tests use made-up values.
- **Names** from [`domain-language.md`](../../domain-language.md); no doc outside `docs/superpowers/` names code.
- **Progress ledger:** `.superpowers/sdd/plan-2a-ledger.md`, with a "Resume here" section after every task.

## Choices for the owner

Approving this plan approves these.

| Choice | Recommended | Why | The other way |
|---|---|---|---|
| What the login asks for | **Every scope and audience the app asks for**, as captured, without `adobe_mc` (an analytics id this project has no business sending) | The authorize request then looks like the app's; a request the app never sends is the account risk | Only `openid offline_access shopping-list` and the shopping list's audience: a token that can do less, but a login request Coop has never seen from the app |
| The `User-Agent` on the client's calls | **The app's own `Dalvik/…` shape**, as the emulator's capture shows it; nothing from the owner's phone | Phase 1 spec §3: send the headers the app sends | An honest string of this project's own |
| When to refresh | **When the access token has expired, or after a 401**, as the app does | The access token lives seven days, so a refresh is rare; the app never refreshes early | Refresh ahead of expiry: more refreshes than the app makes |

## Architecture

- **Where it lives:** the client package, `packages/coop-client/src/coop_client/`. New modules: `errors.py`,
  `config.py`, `login.py`, `session.py`. Home Assistant is not touched in this plan.
- **HTTP:** one `aiohttp.ClientSession`, passed in by the caller (Home Assistant's shared one later).
- **The fake Coop:** `scripts/fake_coop.py`, an `aiohttp` app serving the remote configuration and the token
  endpoint from made-up values shaped like the captured payloads. Its remote configuration points the token
  endpoint at itself, so the client is aimed at it by one URL. Tests run it in-process; a later plan runs it as a
  process beside the dev Home Assistant.

**Published interface** (what #26 and Home Assistant use):

| Name | What |
|---|---|
| `CoopError` | Base of every error below |
| `RefreshRefused` | Coop refused the refresh token: the owner must log in again |
| `TemporaryFailure` | Network, timeout, 5xx, 429, or any answer not recognised: back off |
| `NotFound` | A list or item no longer exists (raised by #26's calls) |
| `BadRedirectAddress` | The pasted address is not the redirect URI, its `state` does not match, it carries an `error`, or Coop refused its code |
| `RemoteConfiguration` | Parsed: the authorize and token endpoints, client id, redirect URI, the shopping list's base URL, and every audience and scope the app asks for |
| `async fetch_remote_configuration(http, url=DEFAULT_URL) -> RemoteConfiguration` | Once per start, with `X-ActionName: AppConfiguration`, no token |
| `new_installation_id() -> str` | 22 random letters and digits, the captured shape; made once at setup and stored by the caller; never the phone's |
| `LoginRequest` | One login attempt: the `url` to open, plus the `state`, `nonce` and PKCE verifier needed to finish it |
| `begin_login(config, installation_id) -> LoginRequest` | Builds the authorize URL with the captured parameters, S256 PKCE, a 12-character `state` and a `nonce` |
| `Tokens` | `access_token`, `refresh_token`, `expires_at` |
| `read_pasted_address(config, login, pasted_address) -> OpenNext \| Code` | Reads an address the owner pasted from the browser (below) |
| `async finish_login(http, config, login, code) -> Tokens` | Exchanges the code |
| `CoopSession(http, config, tokens, on_tokens)` | Holds the tokens. `await session.access_token()` returns a valid one, refreshing first if it has expired. `await session.refresh_after_401(stale_token)` refreshes once, unless another caller already replaced that token. `on_tokens` is awaited with every new `Tokens` before the call returns |

**Where the owner's browser can stop.** On the phone, the login hands back to the app twice, through
addresses the app catches ([how](../../research/2026-12-05-first-capture.md#how-the-login-hands-back-from-mitid)).
A desktop browser cannot open them, so it may stop at either one. The owner pastes the address the browser
stopped at, as often as needed, and the client answers with what to do next:

| The owner pastes | The client answers |
|---|---|
| `https://app.coop.dk/mitid-authentication?url=…` (or the login page that links to it) | `OpenNext`: its `url`, which must be on the login page's host, to open in the same browser |
| `…/deep-link-confirmation?redirect_url=coop-member://…`, or the `coop-member://callback/mitid-result?…` link itself | `OpenNext`: its `returnUrl`, which must be this login's own authorize request (same host, `client_id`, `redirect_uri` and `state`) plus a `login_verifier`, to open in the same browser |
| `https://mobile-app/auth-redirect?code=…&state=…` | `Code`, when `state` matches |
| Anything else, or an `error=` parameter | `BadRedirectAddress` |

MitID itself already worked across devices in the capture: the emulator's browser showed a QR code, which
the owner scanned and approved with the MitID app on their phone. What a desktop browser does at the two
hand-back addresses is [Unknown 8](../../api.md#unknowns); Task 6 finds out. The browser only ever opens the addresses the app's own web view and tab opened.

## Tasks

### Task 0: The spike (MVP first)

The owner's call (2026-12-05): prove the real login before building it properly. A throwaway script under
`local/` (git-ignored, never committed, no tests) does steps 1–3 of Task 6 against the real Coop, on the owner's
yes. Its stop condition is Task 6's. If it works, Tasks 1–8 are built test-first, refined by what it showed,
and Task 6's live run is not repeated unless the code it proves has changed. If it does not, the plan stops for
the owner.

- [x] **Step 1:** Write the spike.
- [x] **Step 2:** Ask the owner for the live run. It ran with the owner in the browser and on MitID, and the
  agent at the spike's start and finish steps.
- [x] **Step 3:** Record what it showed: [the desktop login](../../research/2026-12-05-desktop-login.md). It worked.

### Task 1: The errors

**Files:** create `packages/coop-client/src/coop_client/errors.py`, `packages/coop-client/tests/test_errors.py`.

- [ ] **Step 1:** Write the failing test: the five classes exist and derive from `CoopError`.
- [ ] **Step 2:** Run `uv run pytest packages/coop-client/tests/test_errors.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. Export them from the package.
- [ ] **Step 4:** Run it, then `./scripts/check`. Expected: PASS. Commit.

### Task 2: The fake Coop

**Files:** create `scripts/fake_coop.py`, `tests/test_fake_coop.py`.

- [ ] **Step 1:** Write the failing tests:
  - `GET /appconfig/v1/AppConfiguration` answers the captured shape, with endpoints on the fake's own address;
  - `POST /oauth2/token` with `grant_type=authorization_code` checks the `code_verifier` against the challenge
    it was primed with and answers a token set;
  - with `grant_type=refresh_token` it answers a new token set **with a new refresh token** and marks the old one
    used; a reused or unknown refresh token answers `400 {"error": "invalid_grant"}`;
  - a switch makes it answer 503.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement, with made-up values only.
- [ ] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 3: The remote configuration

**Files:** create `packages/coop-client/src/coop_client/config.py`, `packages/coop-client/tests/test_config.py`.

- [ ] **Step 1:** Write the failing tests against the fake: the parsed fields; the request carries
  `X-ActionName: AppConfiguration` and no `Authorization`; a missing `oidc` or `shoppingListV2` raises
  `TemporaryFailure`; a 5xx or a timeout raises `TemporaryFailure`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 4: The login link

**Files:** create `packages/coop-client/src/coop_client/login.py`, `packages/coop-client/tests/test_login.py`.

- [ ] **Step 1:** Write the failing tests:
  - the URL's host and path are the configuration's authorize endpoint;
  - it carries `response_type=code`, the app's `scope` and `audience`, `client_id`, `redirect_uri`,
    `hideHeader=true`, `app_installation_id`, a fresh 12-character `state` and a fresh `nonce`;
  - `code_challenge` is base64url(SHA-256(verifier)), with `code_challenge_method=S256`;
  - two calls never share a `state`, `nonce` or verifier;
  - `new_installation_id()` is 22 letters and digits.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 5: Reading the pasted address, and the code exchange

**Files:** modify `login.py`, `test_login.py`.

- [ ] **Step 1:** Write the failing tests:
  - each row of the table above, with made-up addresses, and surrounding whitespace ignored;
  - a hand-back whose `returnUrl` is on another host, or carries another `client_id`, `redirect_uri` or `state`,
    raises `BadRedirectAddress`; so does an `OpenNext` target on another host;
  - `read_pasted_address` sends nothing;
  - against the fake, `finish_login` sends exactly `grant_type`, `code`, `client_id`, `code_verifier`,
    `redirect_uri`, and returns `Tokens` with `expires_at` from `expires_in`;
  - a `400 invalid_grant` raises `BadRedirectAddress` ("the code has expired; start again"); a 5xx raises
    `TemporaryFailure`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 6: The live login check (needs the owner's yes)

**Files:** create `scripts/coop_login.py`, `tests/test_coop_login.py`.

The script runs the real login once and stores the result where no agent reads it:

1. it fetches the remote configuration, makes an installation id, and prints the login link;
2. the owner opens the link in their desktop browser, logs in with email and MitID, and pastes each address the
   browser stops at; the script prints the next address to open in the same browser, until it has the code;
3. it finishes the login and writes the refresh token, `expires_at` and the installation id to the file named
   by `--out`, by default `config/.dev-credentials` (mode 600), printing only "logged in, token stored". It
   refuses to overwrite an existing file unless given `--replace`, so a second run cannot orphan the first
   session.

It comes before the session task on purpose: the real login is the owner's go or no-go for the setup design.

**Stop for the owner** if the browser stops anywhere the table above does not name, or if opening a hand-back's
address does not lead on to `https://mobile-app/auth-redirect` carrying `code` and `state`. The setup flow of the
[2026-12-05 spec](../specs/2026-12-05-home-assistant-and-mcp-server.md) depends on this.

- [ ] **Step 1:** Write the failing offline tests: the script against the fake, a hand-back address and then the
  final address fed on stdin,
  `--out` a file under `tmp_path`; the file is written with mode 600; nothing secret reaches stdout or stderr; an
  existing file is not overwritten without `--replace`. No test or agent touches the real
  `config/.dev-credentials`.
- [ ] **Step 2:** Implement; run, then `./scripts/check`. Expected: PASS. Commit.
- [ ] **Step 3:** Ask the owner for the live run, and confirm nothing else of this project holds a Coop session.
- [ ] **Step 4:** The owner runs `uv run python scripts/coop_login.py` in their own terminal. The agent does not
  read `config/.dev-credentials`.
- [ ] **Step 5:** The owner checks their phone is still logged in. Write a dated research file under
  `docs/research/`: what was sent, each address the desktop browser stopped at (host and path only), whether MitID
  showed a QR code as in the capture, and the phone's state; no values. Answer Unknown 8 in `api.md`. Add its row to
  `docs/research/README.md`.

### Task 7: The session and the refresh

**Files:** create `packages/coop-client/src/coop_client/session.py`, `packages/coop-client/tests/test_session.py`.

- [ ] **Step 1:** Write the failing tests against the fake:
  - `access_token()` before expiry sends nothing;
  - after expiry it refreshes once, with exactly `grant_type`, `refresh_token` and `client_id`, and no `scope`;
  - `on_tokens` is awaited with the new tokens **before** `access_token()` returns, and the session never sends
    the old refresh token again;
  - an answer without `refresh_token` keeps the old one;
  - ten concurrent `access_token()` calls on an expired token make **one** refresh;
  - `refresh_after_401(stale)` refreshes once; called again with the same stale token after another caller
    refreshed, it sends nothing;
  - `400 invalid_grant` or `token_inactive`, and a 401, raise `RefreshRefused`; 5xx, 429, a timeout or an
    unrecognised answer raise `TemporaryFailure`; no path calls the authorize endpoint;
  - when `on_tokens` raises, the error reaches the caller and the session still holds the new tokens.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, then `./scripts/check`. Expected: PASS. Commit.

### Task 8: Docs

Invoke `writing-coop-docs` first.

- [ ] [`architecture.md`](../../architecture.md): the client owns the login and the session; the fake Coop in
  the tooling row.
- [ ] [`security.md`](../../security.md): the dev credentials file as a secret; the pasted address as an input
  from outside; the never "no automatic login".
- [ ] [`domain-language.md`](../../domain-language.md): **installation id** and **refused refresh**.
- [ ] [`README.md`](../../../README.md): what the login script costs (a real login, with MitID).
- [ ] Run `./scripts/check`. Mark the PR ready.

## Not in this plan

- A live refresh. The app refreshes only after its access token's seven days; doing it sooner is a request the
  app does not make. It becomes an issue: refresh with the dev credentials once they have expired, on the
  owner's yes, to answer [Unknowns](../../api.md#unknowns) 1 and 3.
- The shopping-list calls ([#26](https://github.com/thomas3650/coop/issues/26)).
- Anything in Home Assistant ([#28](https://github.com/thomas3650/coop/issues/28)).
