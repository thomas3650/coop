"""The client's errors share one base, so a caller can catch every Coop failure at once."""

import coop_client
import pytest
from coop_client import errors
from coop_client.errors import (
    BadRedirectAddress,
    CoopError,
    EarlierLoginAddress,
    EmailLoginUnavailable,
    NotFound,
    RefreshRefused,
    TemporaryFailure,
)


@pytest.mark.parametrize(
    "error",
    [
        RefreshRefused,
        TemporaryFailure,
        NotFound,
        BadRedirectAddress,
        EarlierLoginAddress,
        EmailLoginUnavailable,
    ],
)
def test_every_error_derives_from_coop_error(error: type[Exception]) -> None:
    assert issubclass(error, CoopError)


def test_an_earlier_login_s_address_is_a_bad_redirect_address() -> None:
    assert issubclass(EarlierLoginAddress, BadRedirectAddress)


def test_an_unavailable_email_login_is_neither_a_bad_address_nor_temporary() -> None:
    # It means the client stopped the attempt: not a paste to correct, nor a failure that passes.
    assert not issubclass(EmailLoginUnavailable, BadRedirectAddress)
    assert not issubclass(EmailLoginUnavailable, TemporaryFailure)


def test_coop_error_is_an_exception() -> None:
    assert issubclass(CoopError, Exception)


@pytest.mark.parametrize(
    "name",
    [
        "CoopError",
        "RefreshRefused",
        "TemporaryFailure",
        "NotFound",
        "BadRedirectAddress",
        "EarlierLoginAddress",
        "EmailLoginUnavailable",
    ],
)
def test_the_package_exports_the_errors(name: str) -> None:
    assert getattr(coop_client, name) is getattr(errors, name)
