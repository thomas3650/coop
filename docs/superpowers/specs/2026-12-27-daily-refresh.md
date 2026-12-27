# The daily refresh — design

**Status:** approved by the owner, 2026-12-27, as a proposal in the session. **Issue:** [#56](https://github.com/thomas3650/coop/issues/56). **Builds on:**
[the login flow](2026-12-16-login-flow.md), whose "a refresh only once the access token has expired, or after a
401" this replaces. **Serves:** [R-SETUP-1](../../requirements.md#r-setup-1) (changed: the daily refresh),
[R-ACCOUNT-1](../../requirements.md#r-account-1).

## Intent

The Coop login in Home Assistant ends about every seven days. The access token lasts seven days and is refreshed
only after that, when Coop answers "The refresh token expired." (2026-12-24). No refresh has ever succeeded.

## Behaviour

| When | What happens |
|---|---|
| A day or more after the last refresh or login, at the first call to Coop | One refresh, then the call. The new tokens are stored before the call is sent |
| That refresh is refused | The refresh token is never sent again, across restarts too. The access token stays in use. The log says how long it has left |
| That refresh fails for now (Coop unreachable, a 5xx) | The access token stays in use; the next try is a day later |
| A refresh answers with a new refresh token but is otherwise unreadable | The new refresh token is kept and the next call refreshes with it, once. If that answer is unreadable too, the login has ended |
| The access token has expired | A refresh, as before; if the refresh token was refused earlier, the login has ended and nothing is sent |
| A call answers 401 | A refresh and one retry, as before. If the refresh is refused, that call fails for now, and the login ends only once the 401s have gone on for three hours with no accepted call between |
| An entry made before this version | Its first refresh is due a day after its login |

- A successful refresh is logged at info, with whether Coop gave a new refresh token; never a token.
- No timer of its own: the hourly read brings the refresh with it.

## The account

- At most one more request to Coop a day, the same request the app sends. The app sends it only after a 401, so
  this differs from the app; the owner accepts that (2026-12-27).
- A dead access token may be sent for up to three hours, counted anew after a restart, by calls that
  would have been made anyway.

## Not known until it runs

Whether an early refresh succeeds, whether it starts the refresh token's lifetime over, and whether that lifetime
is longer than a day. The owner's next login on the real Home Assistant shows it. If the lifetime counts from the
login, a login every seven days remains.

## Not in this phase

- The silent re-login: Coop's edge refuses it from Home Assistant.
