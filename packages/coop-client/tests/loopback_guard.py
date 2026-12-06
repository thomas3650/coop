"""The error the tests' HTTP session raises when a test tries to reach anything but the fake."""


class OffLimitsRequest(AssertionError):
    """A test tried to reach a host other than the fake Coop on 127.0.0.1."""
