"""Exceptions raised by the pddikti client."""

from typing import Optional


class PDDIKTIError(Exception):
    """Base exception for all PDDIKTI client errors."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        endpoint: Optional[str] = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.endpoint = endpoint
        super().__init__(message)

    def __str__(self) -> str:
        extra = ""
        if self.status_code is not None:
            extra += f" [HTTP {self.status_code}]"
        if self.endpoint:
            extra += f" [{self.endpoint}]"
        return f"{self.message}{extra}"


class APIConnectionError(PDDIKTIError):
    """Raised when a connection to the API cannot be established."""


class APITimeoutError(PDDIKTIError):
    """Raised when an API request times out."""


class APIRateLimitError(PDDIKTIError):
    """Raised when the API rate limit is exceeded."""


class APIResponseError(PDDIKTIError):
    """Raised when the API returns an error payload or an invalid response."""


class NotFoundError(APIResponseError):
    """Raised when the requested resource or endpoint does not exist."""


class UnsupportedError(PDDIKTIError):
    """Raised when the new upstream website has no equivalent for an endpoint."""


class ValidationError(PDDIKTIError):
    """Raised when an argument fails validation."""


class AuthenticationError(PDDIKTIError):
    """Raised when the API rejects the request as unauthenticated/forbidden."""


class SessionExpiredError(AuthenticationError):
    """Raised when the cached session is expired or the quota is exhausted."""
