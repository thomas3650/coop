"""The session: a valid access token on demand, refreshed only on expiry or after a 401, one
refresh at a time, every new token handed to the caller before it is used."""

import asyncio
import logging

import aiohttp
import pytest
from coop_client.config import RemoteConfiguration
from coop_client.errors import RefreshRefused, TemporaryFailure
from coop_client.session import UNAUTHORIZED_GRACE, CoopSession
from coop_client.tokens import REFRESH_AFTER, Tokens
from fake_coop import FakeCoop

pytest_plugins = ["client_fixtures"]

NOW = 1_000_000.0


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


class Stored:
    """The caller's store: records every Tokens handed to it."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.tokens: list[Tokens] = []

    async def __call__(self, tokens: Tokens) -> None:
        await asyncio.sleep(self.delay)
        self.tokens.append(tokens)


def _session(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    *,
    expired: bool,
    stored: Stored | None = None,
    clock: Clock | None = None,
) -> tuple[CoopSession, Tokens]:
    access, refresh = fake.issue_tokens()
    expires_at = NOW - 1 if expired else NOW + 3600
    tokens = Tokens(
        access_token=access, refresh_token=refresh, expires_at=expires_at, refresh_at=expires_at
    )
    session = CoopSession(http, config, tokens, stored or Stored(), clock=clock or Clock())
    return session, tokens


def _refreshes(fake: FakeCoop) -> int:
    return len(fake.sent("POST", "/oauth2/token"))


async def test_before_expiry_nothing_is_sent(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, tokens = _session(http, config, fake, expired=False)
    assert await session.access_token() == tokens.access_token
    assert fake.requests == []


async def test_after_expiry_it_refreshes_once_with_exactly_the_three_fields(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, tokens = _session(http, config, fake, expired=True)
    new = await session.access_token()
    assert new != tokens.access_token
    (sent,) = fake.requests
    assert sent.path == "/oauth2/token"
    assert sent.form == {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        "client_id": "mobile-app",
    }
    assert "Authorization" not in sent.headers
    assert sent.headers["User-Agent"].startswith("Dalvik/")
    assert await session.access_token() == new
    assert _refreshes(fake) == 1


async def test_the_new_expiry_comes_from_expires_in(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, _ = _session(http, config, fake, expired=True)
    await session.access_token()
    assert session.tokens.expires_at == NOW + 604799


async def test_on_tokens_is_awaited_before_the_token_is_returned(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    stored = Stored(delay=0.05)
    session, _ = _session(http, config, fake, expired=True, stored=stored)
    new = await session.access_token()
    assert [t.access_token for t in stored.tokens] == [new]
    assert stored.tokens[0] == session.tokens


async def test_no_caller_gets_the_new_token_before_it_is_stored(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    stored = Stored(delay=0.1)
    session, _ = _session(http, config, fake, expired=True, stored=stored)
    first = asyncio.create_task(session.access_token())
    async with asyncio.timeout(2):
        while _refreshes(fake) == 0:
            await asyncio.sleep(0.005)
    second = asyncio.create_task(session.access_token())
    await asyncio.sleep(0.05)
    assert not second.done()
    assert stored.tokens == []
    assert await first == await second
    assert len(stored.tokens) == 1


async def test_the_old_refresh_token_is_never_sent_again(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    clock = Clock()
    session, tokens = _session(http, config, fake, expired=True, clock=clock)
    await session.access_token()
    rotated = session.tokens.refresh_token
    assert rotated != tokens.refresh_token
    clock.now = session.tokens.expires_at + 1
    await session.access_token()
    sent = [r.form["refresh_token"] for r in fake.sent("POST", "/oauth2/token") if r.form]
    assert sent == [tokens.refresh_token, rotated]


async def test_an_answer_without_a_refresh_token_keeps_the_old_one(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.omit_refresh_token = True
    stored = Stored()
    session, tokens = _session(http, config, fake, expired=True, stored=stored)
    new = await session.access_token()
    assert new != tokens.access_token
    assert session.tokens.refresh_token == tokens.refresh_token
    assert stored.tokens[0].refresh_token == tokens.refresh_token


async def test_ten_concurrent_callers_make_one_refresh(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.token_delay = 0.05
    stored = Stored()
    session, _ = _session(http, config, fake, expired=True, stored=stored)
    results = await asyncio.gather(*(session.access_token() for _ in range(10)))
    assert len(set(results)) == 1
    assert _refreshes(fake) == 1
    assert len(stored.tokens) == 1


async def test_refresh_after_401_refreshes_once_per_stale_token(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, tokens = _session(http, config, fake, expired=False)
    stale = tokens.access_token
    fresh = await session.refresh_after_401(stale)
    assert fresh != stale
    assert _refreshes(fake) == 1
    assert await session.refresh_after_401(stale) == fresh
    assert _refreshes(fake) == 1


async def test_concurrent_401s_on_one_token_make_one_refresh(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.token_delay = 0.05
    session, tokens = _session(http, config, fake, expired=False)
    results = await asyncio.gather(
        *(session.refresh_after_401(tokens.access_token) for _ in range(5))
    )
    assert len(set(results)) == 1
    assert _refreshes(fake) == 1


@pytest.mark.parametrize("error", ["invalid_grant", "token_inactive"])
async def test_a_refused_refresh_token_is_refresh_refused(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop, error: str
) -> None:
    fake.refresh_error = error
    session, _ = _session(http, config, fake, expired=True)
    with pytest.raises(RefreshRefused):
        await session.access_token()


async def test_a_401_from_the_token_endpoint_is_refresh_refused(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.fail_with = 401
    session, _ = _session(http, config, fake, expired=True)
    with pytest.raises(RefreshRefused):
        await session.access_token()


async def test_after_a_refusal_nothing_more_is_sent_and_no_login_starts(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    session, tokens = _session(http, config, fake, expired=True)
    with pytest.raises(RefreshRefused):
        await session.access_token()
    with pytest.raises(RefreshRefused):
        await session.access_token()
    with pytest.raises(RefreshRefused):
        await session.refresh_after_401(tokens.access_token)
    assert _refreshes(fake) == 1
    assert fake.sent("GET", "/oauth2/auth") == []
    assert [r.path for r in fake.requests] == ["/oauth2/token"]


@pytest.mark.parametrize("status", [500, 502, 503, 429, 403])
async def test_other_failures_are_temporary(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop, status: int
) -> None:
    fake.fail_with = status
    session, _ = _session(http, config, fake, expired=True)
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    assert fake.sent("GET", "/oauth2/auth") == []


async def test_an_unrecognised_400_is_temporary(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.refresh_error = "something_new"
    session, _ = _session(http, config, fake, expired=True)
    with pytest.raises(TemporaryFailure):
        await session.access_token()


async def test_a_timeout_is_temporary_and_not_retried(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("coop_client._http.TIMEOUT", aiohttp.ClientTimeout(total=0.05))
    fake.token_delay = 0.5
    session, _ = _session(http, config, fake, expired=True)
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    assert _refreshes(fake) == 1


async def test_a_temporary_failure_does_not_end_the_session(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    session, tokens = _session(http, config, fake, expired=True)
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    fake.fail_with = None
    assert await session.access_token() != tokens.access_token


async def test_when_on_tokens_fails_the_error_reaches_the_caller_and_the_session_keeps_the_new_tokens(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    class StoreFailed(Exception):
        pass

    async def failing(tokens: Tokens) -> None:
        raise StoreFailed

    access, refresh = fake.issue_tokens()
    old = Tokens(access_token=access, refresh_token=refresh, expires_at=NOW - 1, refresh_at=NOW)
    session = CoopSession(http, config, old, failing, clock=Clock())
    with pytest.raises(StoreFailed):
        await session.access_token()
    assert session.tokens.refresh_token != refresh
    assert fake.refresh_token_used(refresh)
    assert await session.access_token() == session.tokens.access_token
    assert _refreshes(fake) == 1


async def test_the_session_s_repr_hides_the_tokens(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, tokens = _session(http, config, fake, expired=False)
    assert tokens.access_token not in repr(session)
    assert tokens.refresh_token not in repr(session)
    assert tokens.refresh_token not in repr(session.tokens)


# What the log says about a failed refresh. The owner's logger is at WARNING, so each failure
# leaves a warning that names why, and never a token.

ORY_GENERIC = (
    "The provided authorization grant (e.g., authorization code, resource owner credentials) or "
    "refresh token is invalid, expired, revoked, does not match the redirection URI used in the "
    "authorization request, or was issued to another client."
)


async def test_a_refusal_logs_the_whole_description_and_ory_s_hint_and_debug(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.fail_with = 400
    fake.fail_body = {
        "error": "invalid_grant",
        "error_description": ORY_GENERIC + " The refresh token has expired.",
        "error_hint": "Made-up hint.",
        "error_debug": "Made-up debug text.",
    }
    session, tokens = _session(http, config, fake, expired=True)
    with caplog.at_level(logging.WARNING, logger="coop_client"), pytest.raises(RefreshRefused):
        await session.access_token()
    log = caplog.text
    assert "The refresh token has expired." in log
    assert "Made-up hint." in log
    assert "Made-up debug text." in log
    assert tokens.refresh_token not in log


async def test_a_long_error_text_is_cut_short(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.fail_with = 400
    fake.fail_body = {"error": "invalid_grant", "error_description": "x" * 5000}
    session, _ = _session(http, config, fake, expired=True)
    with caplog.at_level(logging.WARNING, logger="coop_client"), pytest.raises(RefreshRefused):
        await session.access_token()
    assert "x" * 500 in caplog.text
    assert "x" * 501 not in caplog.text


async def test_a_refresh_that_cannot_reach_coop_is_logged(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr("coop_client._http.TIMEOUT", aiohttp.ClientTimeout(total=0.05))
    fake.token_delay = 0.5
    session, _ = _session(http, config, fake, expired=True)
    with caplog.at_level(logging.WARNING, logger="coop_client"), pytest.raises(TemporaryFailure):
        await session.access_token()
    assert "The Coop refresh failed for now: could not reach" in caplog.text


async def test_an_unreadable_200_keeps_and_stores_its_new_refresh_token(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    stored = Stored()
    session, old = _session(http, config, fake, expired=True, stored=stored)
    fake.omit_access_token = True
    with caplog.at_level(logging.WARNING, logger="coop_client"), pytest.raises(TemporaryFailure):
        await session.access_token()
    # Coop spent the old refresh token; the new one is held and stored, never dropped.
    assert fake.refresh_token_used(old.refresh_token)
    assert len(stored.tokens) == 1
    kept = stored.tokens[0].refresh_token
    assert kept != old.refresh_token
    assert session.tokens.refresh_token == kept
    # The log names the answer's keys and types, and no value.
    assert "'refresh_token': 'str'" in caplog.text
    assert kept not in caplog.text
    # The next call refreshes with the kept token, and the session goes on.
    fake.omit_access_token = False
    access = await session.access_token()
    assert fake.refresh_token_used(kept)
    assert access == session.tokens.access_token
    assert _refreshes(fake) == 2


async def test_a_kept_refresh_token_is_used_at_once_after_a_401(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    # The clock still counts the access token as valid; a 401 led to the unreadable refresh.
    stored = Stored()
    session, old = _session(http, config, fake, expired=False, stored=stored)
    fake.omit_access_token = True
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(old.access_token)
    kept = stored.tokens[0].refresh_token
    fake.omit_access_token = False
    fake.requests.clear()
    # The stale access token is not handed out again: the next call refreshes with the kept token.
    access = await session.access_token()
    assert access != old.access_token
    assert fake.refresh_token_used(kept)
    assert _refreshes(fake) == 1


async def test_an_unreadable_200_repeating_the_old_refresh_token_stores_nothing(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    stored = Stored()
    session, old = _session(http, config, fake, expired=True, stored=stored)
    fake.fail_with = 200
    fake.fail_body = {"refresh_token": old.refresh_token}
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    assert stored.tokens == []
    assert session.tokens == old


async def test_a_kept_refresh_token_that_cannot_be_stored_raises(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    async def broken(tokens: Tokens) -> None:
        raise OSError("disk full")

    access, refresh = fake.issue_tokens()
    old = Tokens(access_token=access, refresh_token=refresh, expires_at=NOW - 1, refresh_at=NOW)
    session = CoopSession(http, config, old, broken, clock=Clock())
    fake.omit_access_token = True
    with pytest.raises(OSError, match="disk full"):
        await session.access_token()
    # The session still holds the new refresh token: the old one is spent.
    assert session.tokens.refresh_token != refresh


async def test_an_unreadable_200_without_a_new_refresh_token_stores_nothing(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    stored = Stored()
    session, old = _session(http, config, fake, expired=True, stored=stored)
    fake.omit_access_token = True
    fake.omit_refresh_token = True
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    assert stored.tokens == []
    assert session.tokens == old


# The early refresh: once a day while the access token is still good, because Coop's refresh token
# does not outlive it. A failed one leaves the access token in use.


def _due(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    *,
    stored: Stored | None = None,
    clock: Clock | None = None,
) -> tuple[CoopSession, Tokens]:
    """A session whose early refresh is due and whose access token has six days left."""
    access, refresh = fake.issue_tokens()
    tokens = Tokens(
        access_token=access,
        refresh_token=refresh,
        expires_at=NOW + 6 * 24 * 3600,
        refresh_at=NOW,
    )
    session = CoopSession(http, config, tokens, stored or Stored(), clock=clock or Clock())
    return session, tokens


async def test_a_day_after_a_refresh_the_next_one_is_due_and_not_before(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    clock = Clock()
    stored = Stored()
    session, old = _due(http, config, fake, stored=stored, clock=clock)
    first = await session.access_token()
    assert first != old.access_token
    assert stored.tokens == [session.tokens]
    assert session.tokens.refresh_at == NOW + REFRESH_AFTER
    clock.now = NOW + REFRESH_AFTER - 1
    assert await session.access_token() == first
    assert _refreshes(fake) == 1
    clock.now = NOW + REFRESH_AFTER
    assert await session.access_token() != first
    assert _refreshes(fake) == 2


async def test_a_refused_early_refresh_keeps_the_access_token_and_is_never_sent_again(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.refresh_error = "invalid_grant"
    clock = Clock()
    stored = Stored()
    session, old = _due(http, config, fake, stored=stored, clock=clock)
    with caplog.at_level(logging.WARNING, logger="coop_client"):
        assert await session.access_token() == old.access_token
        assert await session.access_token() == old.access_token
    # Said once, not at every call.
    assert caplog.text.count("in use until it expires in 144 hours") == 1
    assert [t.refresh_refused for t in stored.tokens] == [True]
    clock.now = old.expires_at - 1
    assert await session.access_token() == old.access_token
    assert _refreshes(fake) == 1
    # At expiry the login has ended, without sending the refused token again.
    clock.now = old.expires_at
    with pytest.raises(RefreshRefused):
        await session.access_token()
    assert _refreshes(fake) == 1


async def test_a_session_made_from_refused_tokens_does_not_send_them(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    stored = Stored()
    fake.refresh_error = "invalid_grant"
    session, old = _due(http, config, fake, stored=stored)
    await session.access_token()
    fake.requests.clear()
    restarted = CoopSession(http, config, stored.tokens[-1], Stored(), clock=Clock())
    assert await restarted.access_token() == old.access_token
    assert fake.requests == []


async def test_an_early_refresh_that_fails_for_now_waits_a_day(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.fail_with = 503
    clock = Clock()
    stored = Stored()
    session, old = _due(http, config, fake, stored=stored, clock=clock)
    assert await session.access_token() == old.access_token
    assert [t.refresh_at for t in stored.tokens] == [NOW + REFRESH_AFTER]
    fake.fail_with = None
    clock.now = NOW + REFRESH_AFTER - 1
    assert await session.access_token() == old.access_token
    assert _refreshes(fake) == 1
    clock.now = NOW + REFRESH_AFTER
    assert await session.access_token() != old.access_token


async def test_an_unreadable_early_refresh_does_not_go_back_to_the_old_access_token(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, old = _due(http, config, fake)
    fake.omit_access_token = True
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    fake.omit_access_token = False
    assert await session.access_token() != old.access_token


async def test_answers_that_stay_unreadable_end_the_login_after_one_more_refresh(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.omit_access_token = True
    stored = Stored()
    session, _ = _due(http, config, fake, stored=stored)
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    # The same holds after a restart in between: the stored tokens say that one was tried.
    session = CoopSession(http, config, stored.tokens[-1], stored, clock=Clock())
    for _ in range(3):
        with pytest.raises(RefreshRefused):
            await session.access_token()
    assert _refreshes(fake) == 2
    assert stored.tokens[-1].refresh_refused


async def test_a_second_unreadable_answer_ends_the_login_even_with_the_same_refresh_token(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    session, _ = _due(http, config, fake)
    fake.fail_with = 200
    fake.fail_body = {"refresh_token": "fake-rt-kept"}
    with pytest.raises(TemporaryFailure):
        await session.access_token()
    for _ in range(3):
        with pytest.raises(RefreshRefused):
            await session.access_token()
    assert _refreshes(fake) == 2


@pytest.mark.parametrize(
    ("omit", "says"), [(False, "a new refresh token"), (True, "no new refresh token")]
)
async def test_a_refresh_logs_whether_coop_gave_a_new_refresh_token(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
    omit: bool,
    says: str,
) -> None:
    fake.omit_refresh_token = omit
    session, _ = _due(http, config, fake)
    with caplog.at_level(logging.INFO, logger="coop_client"):
        await session.access_token()
    assert f"; Coop gave {says}" in caplog.text
    assert session.tokens.refresh_token not in caplog.text


# A 401 on an access token that has not expired, when the refresh is refused too. Coop has been
# seen to answer one to a token that worked again later, so it does not end the login at once.


async def test_a_401_with_a_refused_refresh_does_not_end_the_login_at_once(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    session, tokens = _session(http, config, fake, expired=False)
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
    assert await session.access_token() == tokens.access_token
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
    assert _refreshes(fake) == 1


async def test_401s_that_go_on_past_the_grace_end_the_login(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    clock = Clock()
    session, tokens = _due(http, config, fake, clock=clock)
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
    clock.now = NOW + UNAUTHORIZED_GRACE - 1
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
    clock.now = NOW + UNAUTHORIZED_GRACE
    with pytest.raises(RefreshRefused):
        await session.refresh_after_401(tokens.access_token)
    with pytest.raises(RefreshRefused):
        await session.access_token()
    assert _refreshes(fake) == 1


async def test_an_accepted_call_starts_the_grace_over(
    http: aiohttp.ClientSession, config: RemoteConfiguration, fake: FakeCoop
) -> None:
    fake.refresh_error = "invalid_grant"
    clock = Clock()
    session, tokens = _due(http, config, fake, clock=clock)
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
    session.token_accepted()
    clock.now = NOW + UNAUTHORIZED_GRACE
    with pytest.raises(TemporaryFailure):
        await session.refresh_after_401(tokens.access_token)
