"""The session: a valid access token on demand, refreshed only on expiry or after a 401, one
refresh at a time, every new token handed to the caller before it is used."""

import asyncio

import aiohttp
import pytest
from coop_client.config import RemoteConfiguration
from coop_client.errors import RefreshRefused, TemporaryFailure
from coop_client.session import CoopSession
from coop_client.tokens import Tokens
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
    tokens = Tokens(access_token=access, refresh_token=refresh, expires_at=expires_at)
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
    old = Tokens(access_token=access, refresh_token=refresh, expires_at=NOW - 1)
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


async def test_a_refused_refresh_logs_the_status_and_the_error(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.refresh_error = "invalid_grant"
    session, tokens = _session(http, config, fake, expired=True)
    with caplog.at_level("INFO", logger="coop_client.session"), pytest.raises(RefreshRefused):
        await session.access_token()
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "status 400" in warnings[0].getMessage()
    assert "invalid_grant" in warnings[0].getMessage()
    assert tokens.refresh_token not in caplog.text
    assert tokens.access_token not in caplog.text


async def test_a_temporary_refresh_failure_logs_its_status(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.fail_with = 503
    session, _ = _session(http, config, fake, expired=True)
    with caplog.at_level("INFO", logger="coop_client.session"), pytest.raises(TemporaryFailure):
        await session.access_token()
    assert "status 503" in caplog.text


async def test_a_stored_refresh_logs_once_at_info(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    session, _ = _session(http, config, fake, expired=True)
    with caplog.at_level("INFO", logger="coop_client.session"):
        await session.access_token()
    ours = [r for r in caplog.records if r.name == "coop_client.session"]
    assert [r.levelname for r in ours] == ["INFO"]


async def test_a_failed_store_is_logged_and_still_raised(
    http: aiohttp.ClientSession,
    config: RemoteConfiguration,
    fake: FakeCoop,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def broken(_: Tokens) -> None:
        raise OSError("disk full")

    access, refresh = fake.issue_tokens()
    tokens = Tokens(access_token=access, refresh_token=refresh, expires_at=NOW - 1)
    session = CoopSession(http, config, tokens, broken, clock=Clock())
    with caplog.at_level("INFO", logger="coop_client.session"), pytest.raises(OSError):
        await session.access_token()
    assert "could not be stored" in caplog.text
