from enum import StrEnum


class ConfigError(ValueError):
    pass


class FailureKind(StrEnum):
    AUTH = "session_required"
    VERIFICATION = "verification_required"
    ACCESS = "access_restricted"
    RATE_LIMIT = "rate_limited"
    NETWORK = "network_failure"
    BROWSER = "browser_failure"
    MARKUP = "unknown_markup"


INTERVENTION = frozenset(
    {FailureKind.AUTH, FailureKind.VERIFICATION, FailureKind.ACCESS}
)


class SiteError(Exception):
    def __init__(self, kind: FailureKind, retry_after: str | None = None):
        super().__init__(kind.value)
        self.kind = kind
        self.retry_after = retry_after


class ProfileBusy(RuntimeError):
    pass


class SelectionError(RuntimeError):
    pass
