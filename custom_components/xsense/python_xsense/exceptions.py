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


class UnsupportedChallenge(AuthFailed):
    """Cognito requested a sign-in challenge this integration cannot complete.

    Only ``PASSWORD_VERIFIER`` (SRP) is supported. MFA challenges such as
    ``SMS_MFA``/``SOFTWARE_TOKEN_MFA`` and ``NEW_PASSWORD_REQUIRED`` need the
    X-Sense app; surface a distinct reason instead of a generic auth failure.
    """

    reason = "mfa_not_supported"

    def __init__(self, challenge: str | None) -> None:
        self.challenge = challenge or "unknown"
        super().__init__(
            "X-Sense sign-in requires an unsupported challenge: "
            f"{self.challenge}. Complete sign-in in the X-Sense app; "
            "additional verification challenges are not supported here."
        )


class APIFailure(XSenseError):
    pass


class NotFoundError(XSenseError):
    pass
