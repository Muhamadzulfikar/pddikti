"""pddikti — unofficial Python client for the PDDIKTI public API."""

from typing import Optional

from .client import Client
from .exceptions import (
    APIConnectionError,
    APIRateLimitError,
    APIResponseError,
    APITimeoutError,
    AuthenticationError,
    NotFoundError,
    PDDIKTIError,
    SessionExpiredError,
    UnsupportedError,
    ValidationError,
)
from .session import (
    BaseSessionProvider,
    ManualCookieSession,
    PlaywrightSession,
    Session,
    SessionStore,
    default_session_file,
)

__version__ = "0.2.0"


def api(
    base_url: Optional[str] = None,
    session=None,
    cf_clearance: Optional[str] = None,
    user_agent: Optional[str] = None,
    auto_cookie: bool = False,
    **kwargs,
) -> Client:
    """Backwards-compatible factory mirroring ``pddiktipy.api``.

    A session is handled automatically (Playwright + on-disk cache). If
    ``session`` is a :class:`~pddikti.session.BaseSessionProvider` it is used as
    the provider; if it is a ``requests.Session`` it is used as the HTTP layer.
    """
    import requests

    provider = None
    http_session = None
    if isinstance(session, BaseSessionProvider):
        provider = session
    elif isinstance(session, requests.Session):
        http_session = session

    return Client(
        session=provider,
        base_url=base_url,
        cf_clearance=cf_clearance,
        http_session=http_session,
        **kwargs,
    )


__all__ = [
    "api",
    "Client",
    "PDDIKTIError",
    "APIConnectionError",
    "APITimeoutError",
    "APIRateLimitError",
    "APIResponseError",
    "NotFoundError",
    "UnsupportedError",
    "ValidationError",
    "AuthenticationError",
    "SessionExpiredError",
    "BaseSessionProvider",
    "PlaywrightSession",
    "ManualCookieSession",
    "Session",
    "SessionStore",
    "default_session_file",
    "__version__",
]
