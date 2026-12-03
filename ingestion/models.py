"""Shared ingestion data structures."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RejectedRow:
    """A source row that could not be normalized, with a machine-readable reason."""

    row: dict[str, Any]
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Batch:
    """A unit of extraction. ``rows`` are already canonicalized to strings/None.

    The loader is responsible for adding technical columns and computing the
    row hash; the extractor only guarantees canonical business values.
    """

    source: str
    entity: str
    batch_id: str
    rows: list[dict[str, Any]]
    rejected: list[RejectedRow] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    extracted_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.columns and self.rows:
            seen: list[str] = []
            for row in self.rows:
                for key in row:
                    if key not in seen:
                        seen.append(key)
            self.columns = seen


def row_hash(row: dict[str, Any], columns: list[str] | None = None) -> str:
    """Deterministic hash over business columns (technical columns excluded).

    Values are canonicalized by the extractor, so two identical source rows
    produce the same hash across runs and across resent files.
    """
    keys = columns or sorted(row)
    canonical = {key: row.get(key) for key in sorted(keys)}
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def deterministic_batch_id(source: str, parts: list[str]) -> str:
    """Build a stable batch id from source and content-derived parts."""
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{source}:{digest}"
