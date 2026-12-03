"""Paginated REST extractor with rate limiting and retry/backoff.

The demo points this at the bundled mock API. The contract is a generic
paginated JSON envelope so a real client endpoint can implement the same shape.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ingestion.contracts.schema import SourceContract
from ingestion.extractors.common import normalize_row
from ingestion.models import Batch, RejectedRow


class TransientHttpError(RuntimeError):
    """Retryable upstream error (429 or 5xx)."""


class RestApiExtractor:
    """Extract paginated JSON from an HTTP endpoint."""

    def __init__(
        self,
        base_url: str,
        endpoint: str,
        contract: SourceContract,
        token: str | None = None,
        page_size: int = 100,
        rate_limit_per_sec: float = 10.0,
        source: str = "api",
        timeout: float = 30.0,
        max_pages: int = 10_000,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.endpoint = endpoint.lstrip("/")
        self.contract = contract
        self.source = source
        self.token = token
        self.page_size = page_size
        self.min_interval = 1.0 / rate_limit_per_sec if rate_limit_per_sec > 0 else 0.0
        self.timeout = timeout
        self.max_pages = max_pages
        self._last_request = 0.0

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_request = time.monotonic()

    @retry(
        retry=retry_if_exception_type((httpx.TransportError, TransientHttpError)),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=8),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _get(self, client: httpx.Client, page: int, since: str | None) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "page_size": self.page_size}
        if since:
            params["since"] = since
        self._throttle()
        response = client.get(
            f"{self.base_url}/{self.endpoint}", params=params, headers=self._headers()
        )
        if response.status_code == 429 or response.status_code >= 500:
            raise TransientHttpError(f"upstream {response.status_code}")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("unexpected REST payload: expected object")
        return payload

    def _pages(self, since: datetime | None) -> Iterator[tuple[int, dict[str, Any]]]:
        since_text = since.date().isoformat() if isinstance(since, datetime) else since
        with httpx.Client(timeout=self.timeout) as client:
            page: int | None = 1
            for _ in range(self.max_pages):
                if page is None:
                    return
                payload = self._get(client, page, since_text)
                yield page, payload
                next_page = payload.get("next_page")
                page = int(next_page) if next_page is not None else None

    def extract(self, since: datetime | None = None) -> Iterable[Batch]:
        """Yield one batch per page."""
        for page, payload in self._pages(since):
            raw_rows = payload.get("data", [])
            if not isinstance(raw_rows, list):
                raise ValueError("unexpected REST payload: 'data' must be a list")
            rows: list[dict[str, Any]] = []
            rejected: list[RejectedRow] = []
            for raw in raw_rows:
                row, error = normalize_row(raw, self.contract)
                if error is not None:
                    rejected.append(error)
                elif row is not None:
                    rows.append(row)

            content_hash = hashlib.sha256(
                json.dumps(raw_rows, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()[:16]
            yield Batch(
                source=self.contract.source,
                entity=self.contract.entity,
                batch_id=f"{self.contract.source}:page-{page}:{content_hash}",
                rows=rows,
                rejected=rejected,
                metadata={
                    "page": page,
                    "next_page": payload.get("next_page"),
                    "total": payload.get("total"),
                    "rows_read": len(rows) + len(rejected),
                },
            )
