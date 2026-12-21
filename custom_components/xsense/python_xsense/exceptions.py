class XSenseError(Exception):
    pass


class FeatureUnavailable(XSenseError):
    """A device restriction with a stable reason code for API consumers."""

    def __init__(self, message: str, *, reason: str, **details: object) -> None:
        super().__init__(message)
        self.reason = reason
        self.details = details


class SessionExpired(XSenseError):
    pass


class AuthFailed(XSenseError):
    pass


class APIFailure(XSenseError):
    pass


class NotFoundError(XSenseError):
    pass
