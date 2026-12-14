"""HTTP transport: headers, retries, re-authentication and error mapping."""

import base64
from typing import Any, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .endpoints import API_BASE, ORIGIN, clean_params
from .exceptions import (
    APIConnectionError,
    APIRateLimitError,
    APIResponseError,
    APITimeoutError,
    AuthenticationError,
    NotFoundError,
)
from .session import DEFAULT_USER_AGENT, HOME_URL, BaseSessionProvider


class Transport:
    """Low-level GET helper bound to a session provider."""

    def __init__(
        self,
        provider: BaseSessionProvider,
        base_url: Optional[str] = None,
        timeout: int = 30,
        cf_clearance: Optional[str] = None,
        http_session: Optional[requests.Session] = None,
    ) -> None:
        self.provider = provider
        self.base_url = (base_url or API_BASE).rstrip("/")
        self.timeout = timeout
        self.cf_clearance = cf_clearance
        self._owns_session = http_session is None
        self.http = http_session or requests.Session()
        if self._owns_session:
            retry = Retry(
                total=3,
                backoff_factor=1,
                status_forcelist=[429, 500, 502, 503, 504],
                allowed_methods=["GET", "HEAD", "OPTIONS"],
            )
            adapter = HTTPAdapter(max_retries=retry)
            self.http.mount("http://", adapter)
            self.http.mount("https://", adapter)

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if path.startswith("/"):
            return ORIGIN + path
        return f"{self.base_url}/{path.lstrip('/')}"

    def _headers(self, session) -> dict:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9,mt;q=0.8",
            "Origin": ORIGIN,
            "Referer": HOME_URL,
            "User-Agent": session.user_agent or DEFAULT_USER_AGENT,
            "Cookie": session.cookie_header(),
        }
        if self.cf_clearance:
            headers["Cookie"] += f"; cf_clearance={self.cf_clearance}"
        return headers

    @staticmethod
    def _auth_failure(response: requests.Response) -> bool:
        if response.status_code in (401, 403):
            return True
        if "json" in response.headers.get("content-type", ""):
            try:
                body = response.json()
            except ValueError:
                return False
            if isinstance(body, dict):
                message = str(body.get("message", "")).lower()
                if "captcha" in message or "forbidden" in message:
                    return True
        return False

    @staticmethod
    def _raise_for_status(response: requests.Response, endpoint: str) -> None:
        code = response.status_code
        if code == 429:
            retry_after = response.headers.get("Retry-After", "60")
            raise APIRateLimitError(
                f"Rate limit exceeded. Retry after {retry_after} seconds",
                status_code=code,
                endpoint=endpoint,
            )
        if code in (401, 403):
            raise AuthenticationError("Access forbidden", status_code=code, endpoint=endpoint)
        if code == 404:
            raise NotFoundError("Endpoint not found", status_code=code, endpoint=endpoint)
        if 500 <= code < 600:
            raise APIResponseError(f"Server error: {code}", status_code=code, endpoint=endpoint)
        if code >= 400:
            raise APIResponseError(f"HTTP {code}", status_code=code, endpoint=endpoint)

    @staticmethod
    def _parse(response: requests.Response, endpoint: str) -> Any:
        try:
            data = response.json()
        except ValueError as exc:
            raise APIResponseError(
                f"Invalid JSON response: {exc}",
                status_code=response.status_code,
                endpoint=endpoint,
            ) from exc
        if isinstance(data, dict) and data.get("status") == "error":
            message = data.get("message") or "API error"
            if "not found" in message.lower():
                raise NotFoundError(message, status_code=response.status_code, endpoint=endpoint)
            raise APIResponseError(message, status_code=response.status_code, endpoint=endpoint)
        return data

    def _send(
        self,
        method: str,
        url: str,
        headers: dict,
        params,
        json_body,
    ) -> requests.Response:
        try:
            return self.http.request(
                method,
                url,
                headers=headers,
                params=params,
                json=json_body,
                timeout=self.timeout,
            )
        except requests.Timeout as exc:
            raise APITimeoutError(
                f"Request timeout after {self.timeout} seconds", endpoint=url
            ) from exc
        except requests.ConnectionError as exc:
            raise APIConnectionError(f"Connection error: {exc}", endpoint=url) from exc
        except requests.RequestException as exc:
            raise APIResponseError(f"Request failed: {exc}", endpoint=url) from exc

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict] = None,
        json_body: Any = None,
        raw: bool = False,
        allow_refresh: bool = True,
        accept: Optional[str] = None,
    ) -> Any:
        session = self.provider.get()
        url = self._url(path)
        params = clean_params(params)
        headers = self._headers(session)
        if accept:
            headers["Accept"] = accept
        response = self._send(method, url, headers, params, json_body)

        if allow_refresh and self._auth_failure(response):
            session = self.provider.refresh()
            headers = self._headers(session)
            if accept:
                headers["Accept"] = accept
            response = self._send(method, url, headers, params, json_body)

        self.provider.mark_used()
        self._raise_for_status(response, url)

        if raw:
            return response.content, response.headers.get("content-type", "")
        return self._parse(response, url)

    def get(self, path: str, *, params: Optional[dict] = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, json_body: Any = None, params: Optional[dict] = None) -> Any:
        return self.request("POST", path, json_body=json_body, params=params)

    def get_raw(self, path: str, *, params: Optional[dict] = None) -> Tuple[bytes, str]:
        return self.request("GET", path, params=params, raw=True)

    def get_text(self, path: str, *, params: Optional[dict] = None) -> str:
        """GET an HTML/React flight page and decode it as text."""
        content, content_type = self.request(
            "GET", path, params=params, raw=True, accept="text/html"
        )
        encoding = "utf-8"
        if "charset=" in content_type:
            encoding = content_type.split("charset=", 1)[1].split(";", 1)[0].strip() or encoding
        return content.decode(encoding, errors="replace")

    def get_image_base64(self, path: str, *, params: Optional[dict] = None) -> str:
        content, _ = self.get_raw(path, params=params)
        return base64.b64encode(content).decode("ascii")

    def close(self) -> None:
        try:
            if self._owns_session:
                self.http.close()
        finally:
            self.provider.close()
