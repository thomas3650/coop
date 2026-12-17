# The login flow — design

**Status:** approved by the owner, 2026-12-16; built as the email login in 0.4.0 and withdrawn in 0.4.1, because Coop's edge refuses Home Assistant on the login's pages ([the dev test](../../research/2026-12-16-email-login-capture.md#the-dev-test-on-2026-12-17)). The silent re-login is not built, for the same reason. **Issue:** #53. **Builds on:** the paste-back login of the
[Home Assistant and MCP server spec](2026-12-05-home-assistant-and-mcp-server.md), and the login's
diagnostics in #52. **Serves:** [R-SETUP-1](../../requirements.md#r-setup-1) (changed, below),
[R-ACCOUNT-1](../../requirements.md#r-account-1), [R-ACCOUNT-2](../../requirements.md#r-account-2), and a new
story, R-SETUP-3 (below).

## Intent

- A first login takes three pasted addresses; a re-login takes one when the browser still holds Coop's login,
  three when it does not.
- On the real Home Assistant, Coop refused the refresh token about three days after setup and again at the access
  token's seven-day expiry, so the login ended with no refresh ever succeeding ([notes](../../notes.md)).
- In the app the owner does not log in every week (owner, 2026-12-16). When written, this spec inferred that the
  app recovers from a refused refresh with a silent login in its web view. Capture 1 measured it: the app's own
  HTTP client, not the web view, logs in again with the last login's cookie and `id_token`
  ([A-AUTH-1](../../api.md#a-auth-1); [the silent re-login](../../research/2026-12-16-email-login-capture.md#the-silent-re-login)).

The aim: a login that takes the email or phone and one paste, and a login that lasts as the app's does.

## Requirements

- **R-SETUP-1, changed:** "set up through a one-time browser login that I approve with MitID on my phone, and Home
  Assistant does not log in again on its own" becomes "set up through a login I start in Home Assistant and approve
  with MitID on my phone. When Coop refuses the refresh, Home Assistant tries one silent re-login, as the app does,
  and only if that fails does a re-login I start ask for my phone again."
- **R-SETUP-3** As the owner, a login or a re-login takes my email or phone, filled in from last time, one MitID
  approval and one pasted address.

## The login

Home Assistant takes the web view's part of the app's login; the owner's browser takes the Chrome tab's part, as
the app splits it ([the steps](../../research/2026-12-05-first-capture.md#how-the-login-hands-back-from-mitid)).

| Step | Who | What happens |
|---|---|---|
| 1 | Owner | Types the email or phone; on a re-login it is filled in |
| 2 | Home Assistant | Sends the authorize request, as today, and follows it to the login page, keeping the cookies the answers set, for this login only |
| 3 | Home Assistant | Sends the login page's email call, `POST api/web/v1/session/auth-redirect`, and reads the MitID link from its answer, which names the next page; that page is not loaded |
| 4 | Owner | Opens the MitID link in their browser, approves in the MitID app, lands on Coop's page that asks to open the app, and pastes its address |
| 5 | Home Assistant | Checks the pasted address as today: this login's own authorize request with a `login_verifier`. Opens it with the login's cookies, follows it to the redirect address without loading that, checks the state and exchanges the code |

- Every request in steps 2, 3 and 5 carries the headers and cookies capture 1 shows the web view sending, in the
  same order. Nothing is guessed.
- **Fallback.** Any answer Home Assistant does not expect in steps 2, 3 or 5 (a status, a shape, a bot check)
  ends that attempt with no retry, and the dialog offers today's paste-back login.
- The email or phone is kept in the config entry and never logged.

## Staying logged in

- Unchanged: a refresh only once the access token has expired, or after a 401.
- **One silent re-login.** When Coop refuses the refresh, Home Assistant sends what capture 1 showed the app
  sending to recover, with the Coop login cookies it kept from the last login. If Coop answers with a code, the new
  tokens are stored and nothing is shown. If Coop asks for anything (the login page, MitID) or answers anything
  else, Home Assistant stops and opens the re-login for the owner.
- At most one silent re-login per refused refresh, never retried.
- Once it has failed, Home Assistant sends nothing to Coop until the owner logs in again, across restarts and
  reloads too.
- The cookies kept for it are only those capture 1 showed the recovery needs: `oauth2_authentication_session`,
  with the last login's `id_token`. The email login keeps them from its first login, so the silent re-login works
  without one more login. They are a credential, kept like the
  refresh token and never logged.

## The captures

Each on the owner's fresh yes, with the real Home Assistant's integration stopped during the run, on the
[rig](../../reverse-engineering.md), recording only what the app does when used normally.

| Capture | What the app does | What it records |
|---|---|---|
| 1. The email step | A fresh login in the emulator's app, to MitID and back | For each request from the authorize request to the redirect: method, host, path, header names, the values that are not secret (user agent, origin, referer, content type), cookie names per host, where any anti-forgery token comes from, and whether a bot check or CAPTCHA runs |
| 2. The recovery (not run: capture 1 answered it) | The emulator's app left logged in and closed, then opened after its access token's seven days | Whether it refreshes; the token endpoint's answer (status and error fields); what it sends next, with the same detail as capture 1; whether the owner is asked for anything |

- **Stop conditions.** A bot check or CAPTCHA in capture 1 drops the email login: the paste-back login stays. If
  capture 2 shows the app asking the owner, or no silent recovery, the silent re-login is dropped.
- What each capture shows goes in a dated file in `docs/research/`, and its endpoints in [`api.md`](../../api.md).

## What protects the account

- Only requests a capture shows the app sending, in its order, with its headers.
- As many logins as today, plus at most one silent re-login per refused refresh.
- On anything unexpected: stop, no retry, and hand over to the owner.
- One login or re-login at a time. Setup does not take the hub's lock: a re-login runs only while the hub is stopped
  after a refused refresh, and a first setup has no hub.
- Fewer requests than the app, never more: the email login skips the `mit-id` page and the login page's own
  scripts, styles and images, which the web view loads; their content is not used.

## Owner's calls

1. **The email in Home Assistant.** Answered: yes, after capture 1 (owner, 2026-12-16).
2. **Remember the email or phone.** Answered: yes, filled in at a re-login (owner, 2026-12-16).
3. **A silent re-login.** Answered: yes, one, after capture 2 (owner, 2026-12-16).
4. **A refused login across restarts.** Answered: as recommended (owner, 2026-12-16). Recommended: once the silent
   re-login has failed, Home Assistant sends nothing to Coop until the owner logs in, across restarts and reloads
   too. Today a reload sends the refused refresh token again. The other way: keep today's behaviour.
5. **The order of the work.** Answered: as recommended (owner, 2026-12-16); then changed after capture 1, which
   showed the app's recovery, by the agent the owner left it to (owner, 2026-12-16): capture 2 is not run, the
   email login keeps the session cookie and `id_token` from its first login, and the silent re-login's plan follows
   the email login with no wait. The first answer was: capture 1, then a PR with
   the email login; capture 2, then a PR with the silent re-login. Capture 2 takes at least seven days, so the email login does not wait for it. The other way: both
   captures first, then one PR.

## Verification

- Unit tests against the fake Coop, which gains a login page: the email call, the MitID link, the cookies, the
  return after MitID, the fallback on each unexpected answer, a silent re-login that succeeds, one that is asked
  for anything, one that fails, and no retry.
- In the dev Home Assistant, on the owner's fresh yes and with the real Home Assistant's integration stopped: a
  login with the email and one paste.

## Not in this phase

- Login by member number: the app offers it, and it was never captured.
- Home Assistant receiving the MitID result itself, with no paste.
- More than one silent re-login per refused refresh.
