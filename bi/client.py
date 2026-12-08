"""Small Metabase HTTP client used by the dashboard provisioner."""

from __future__ import annotations

from typing import Any

import httpx


class MetabaseError(RuntimeError):
    """Raised when Metabase returns an unexpected response."""


class MetabaseClient:
    """Authenticated Metabase API client using a session token."""

    def __init__(self, base_url: str, *, timeout: float = 60.0) -> None:
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self._session_id: str | None = None

    def __enter__(self) -> MetabaseClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._client.close()

    def _headers(self) -> dict[str, str]:
        if self._session_id is None:
            return {}
        return {"X-Metabase-Session": self._session_id}

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call the API and raise a useful error for non-2xx responses."""
        response = self._client.request(method, path, headers=self._headers(), **kwargs)
        if response.is_error:
            body = response.text[:2000]
            raise MetabaseError(f"{method} {path} returned {response.status_code}: {body}")
        if not response.content:
            return None
        return response.json()

    def get(self, path: str, **kwargs: Any) -> Any:
        """Perform a GET request."""
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> Any:
        """Perform a POST request."""
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> Any:
        """Perform a PUT request."""
        return self.request("PUT", path, **kwargs)

    def authenticate(
        self,
        *,
        email: str,
        password: str,
        site_name: str,
        site_locale: str,
    ) -> None:
        """Set up the first admin when needed, then open a session."""
        properties = self.get("/api/session/properties")
        setup_token = properties.get("setup-token")
        if setup_token and not properties.get("has-user-setup", False):
            self.post(
                "/api/setup",
                json={
                    "token": setup_token,
                    "user": {
                        "first_name": "Data",
                        "last_name": "Harbor",
                        "email": email,
                        "password": password,
                        "site_name": site_name,
                    },
                    "prefs": {
                        "site_name": site_name,
                        "site_locale": site_locale,
                        "allow_tracking": False,
                    },
                },
            )

        session = self.post("/api/session", json={"username": email, "password": password})
        self._session_id = session["id"]


__all__ = ["MetabaseClient", "MetabaseError"]
