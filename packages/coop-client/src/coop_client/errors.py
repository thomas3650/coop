"""The errors the Coop client raises.

Messages never carry a token, a code, a PKCE verifier, an installation id, a pasted address, an
email or phone, a cookie, or a login challenge or verifier.
"""


class CoopError(Exception):
    """Base of every error the Coop client raises."""


class RefreshRefused(CoopError):
    """Coop refused the refresh token: the owner must log in again.

    The client never starts a login on its own; the caller shows this to the owner.
    """


class TemporaryFailure(CoopError):
    """Network, timeout, 5xx, 429, or any answer the client does not recognise: back off."""


class NotFound(CoopError):
    """A list or an item no longer exists."""


class BadRedirectAddress(CoopError):
    """The pasted address cannot finish this login.

    It is not an address of this login, its state does not match, it carries an error, or Coop
    refused its code.
    """


class EarlierLoginAddress(BadRedirectAddress):
    """The pasted address is a login's, but its state is not this login's: it ends an earlier one.

    A browser that remembers an earlier login at Coop can be sent back to that login's end.
    """


class EmailLoginUnavailable(CoopError):
    """Coop answered something the email login does not expect, and the client stopped the attempt
    there: it sent nothing after that answer.

    It is neither a bad paste nor a passing failure. The message is fixed text naming the step,
    never a value from the answer or the request.
    """
