"""A client for the Coop app's shopping-list API."""

from coop_client import errors
from coop_client.errors import (
    BadRedirectAddress,
    CoopError,
    NotFound,
    RefreshRefused,
    TemporaryFailure,
)

__all__ = [
    "BadRedirectAddress",
    "CoopError",
    "NotFound",
    "RefreshRefused",
    "TemporaryFailure",
    "errors",
]
