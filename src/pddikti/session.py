"""Session handling for the PDDIKTI API.

The upstream protects its API with a Cloudflare Turnstile challenge. The web
app solves it once and exchanges the token at ``POST /api/session`` for a
session cookie (``__Host-pddikti_vs``) that authenticates subsequent requests.

Two providers are offered:

* :class:`PlaywrightSession` — solves Turnstile in a real browser and caches the
  resulting cookie on disk.
* :class:`ManualCookieSession` — uses a cookie you paste from DevTools, with no
  browser dependency.
"""

import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from .endpoints import now_ms
from .exceptions import AuthenticationError, SessionExpiredError

HOME_URL = "https://pddikti.kemdiktisaintek.go.id/"
COOKIE_NAME = "__Host-pddikti_vs"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)


def default_session_file() -> Path:
    override = os.environ.get("PDDIKTI_SESSION")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "pddikti_session.json"


@dataclass
class Session:
    """A PDDIKTI session cookie plus its metadata."""

    cookie_name: str = COOKIE_NAME
    cookie_value: str = ""
    user_agent: str = ""
    obtained_at: int = 0
    expires_at: Optional[int] = None
    max_requests: Optional[int] = None
    requests_used: int = 0
    solved_ip: Optional[str] = None

    def is_expired(self, margin_seconds: int = 30) -> bool:
        if self.expires_at is None:
            return False
        return now_ms() > self.expires_at - margin_seconds * 1000

    def quota_low(self, reserve: int = 10) -> bool:
        if self.max_requests is None:
            return False
        return self.requests_used >= self.max_requests - reserve

    def remaining(self) -> Optional[int]:
        if self.max_requests is None:
            return None
        return max(self.max_requests - self.requests_used, 0)

    def cookie_header(self) -> str:
        return f"{self.cookie_name}={self.cookie_value}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in allowed})


class SessionStore:
    """Persist a :class:`Session` as JSON on disk."""

    def __init__(self, path: Optional[os.PathLike] = None) -> None:
        self.path = Path(path).expanduser() if path else default_session_file()

    def load(self) -> Optional[Session]:
        if not self.path.exists():
            return None
        try:
            return Session.from_dict(json.loads(self.path.read_text()))
        except (OSError, ValueError, TypeError):
            return None

    def save(self, session: Session) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(session.to_dict(), indent=2))
        except OSError:
            pass


class BaseSessionProvider:
    """Interface implemented by all session providers."""

    def get(self) -> Session:
        raise NotImplementedError

    def refresh(self) -> Session:
        raise NotImplementedError

    def mark_used(self, count: int = 1) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass


class PlaywrightSession(BaseSessionProvider):
    """Solve Cloudflare Turnstile in a real browser and cache the session."""

    def __init__(
        self,
        session_file: Optional[os.PathLike] = None,
        headless: Optional[bool] = None,
        keyword: str = "budi",
        timeout: int = 90,
    ) -> None:
        self.store = SessionStore(session_file)
        if headless is None:
            headless = os.environ.get("PDDIKTI_HEADLESS", "0") == "1"
        self.headless = headless
        self.keyword = keyword
        self.timeout = timeout
        self._session: Optional[Session] = self.store.load()
        self._lock = threading.RLock()
        self._dirty = 0

    def get(self) -> Session:
        with self._lock:
            if (
                self._session
                and self._session.cookie_value
                and not self._session.is_expired()
                and not self._session.quota_low()
            ):
                return self._session
            return self._login()

    def refresh(self) -> Session:
        with self._lock:
            return self._login()

    def mark_used(self, count: int = 1) -> None:
        with self._lock:
            if not self._session:
                return
            self._session.requests_used += count
            self._dirty += count
            if self._dirty >= 10 or self._session.quota_low():
                self._dirty = 0
                self.store.save(self._session)

    def close(self) -> None:
        with self._lock:
            if self._session:
                self.store.save(self._session)

    def _login(self) -> Session:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise AuthenticationError(
                "Playwright is required for automatic login. Install it with "
                "`pip install 'pddikti[login]'` and `playwright install chromium`, "
                "or use ManualCookieSession."
            ) from exc

        meta: dict = {}
        with sync_playwright() as pw:
            browser = self._launch(pw)
            try:
                context = browser.new_context(locale="en-US")
                page = context.new_page()

                def on_response(response):
                    if "/api/session" in response.url and response.request.method == "POST":
                        try:
                            payload = response.json().get("data", {}) or {}
                            meta.update(payload)
                        except Exception:
                            pass

                page.on("response", on_response)
                page.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)

                # The new site creates the session automatically once the
                # Turnstile challenge is solved. Give it a moment, then submit
                # a search to trigger the flow if it has not happened yet.
                cookie = self._poll_cookie(context, timeout=10)
                if not cookie:
                    try:
                        box = page.locator('input[placeholder*="Kata kunci" i]')
                        if box.count() == 0:
                            box = page.locator('input[type="text"]')
                        box = box.first
                        box.click()
                        box.fill(self.keyword)
                        page.keyboard.press("Enter")
                    except Exception:
                        pass
                    cookie = self._poll_cookie(context)

                user_agent = page.evaluate("() => navigator.userAgent")
            finally:
                browser.close()

        if not cookie:
            raise SessionExpiredError(
                "Could not obtain a PDDIKTI session: the Turnstile challenge did "
                "not complete. Retry without headless mode, or use "
                "ManualCookieSession with a cookie copied from your browser."
            )

        session = Session(
            cookie_name=COOKIE_NAME,
            cookie_value=cookie,
            user_agent=user_agent,
            obtained_at=int(time.time()),
            expires_at=meta.get("expires_at"),
            max_requests=meta.get("max_requests"),
            requests_used=0,
        )
        self._session = session
        self.store.save(session)
        return session

    def _poll_cookie(self, context, timeout: Optional[int] = None) -> Optional[str]:
        deadline = time.time() + (timeout if timeout is not None else self.timeout)
        while time.time() < deadline:
            for cookie in context.cookies():
                if cookie["name"] == COOKIE_NAME and cookie["value"]:
                    return cookie["value"]
            time.sleep(1)
        return None

    def _launch(self, pw):
        args = ["--disable-blink-features=AutomationControlled"]
        try:
            return pw.chromium.launch(channel="chrome", headless=self.headless, args=args)
        except Exception:
            return pw.chromium.launch(headless=self.headless, args=args)


class ManualCookieSession(BaseSessionProvider):
    """Use a session cookie supplied by the caller (no browser needed)."""

    def __init__(
        self,
        cookie: str,
        user_agent: Optional[str] = None,
        cookie_name: str = COOKIE_NAME,
        expires_at: Optional[int] = None,
        max_requests: Optional[int] = None,
    ) -> None:
        name, value = self._parse(cookie, cookie_name)
        self._session = Session(
            cookie_name=name,
            cookie_value=value,
            user_agent=user_agent or DEFAULT_USER_AGENT,
            obtained_at=int(time.time()),
            expires_at=expires_at,
            max_requests=max_requests,
        )

    @staticmethod
    def _parse(cookie: str, default_name: str):
        cookie = (cookie or "").strip()
        if not cookie:
            raise AuthenticationError("Cookie value cannot be empty")
        if "=" in cookie:
            name, value = cookie.split("=", 1)
            return name.strip(), value.strip()
        return default_name, cookie

    def get(self) -> Session:
        if self._session.is_expired():
            raise SessionExpiredError(
                "The supplied session cookie is expired; copy a fresh cookie."
            )
        return self._session

    def refresh(self) -> Session:
        raise SessionExpiredError(
            "ManualCookieSession cannot refresh itself; provide a new cookie."
        )

    def mark_used(self, count: int = 1) -> None:
        self._session.requests_used += count
