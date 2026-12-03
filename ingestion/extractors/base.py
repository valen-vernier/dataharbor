"""Abstract extractor interface shared by file, relational and REST sources."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol, runtime_checkable

from ingestion.models import Batch


@runtime_checkable
class Extractor(Protocol):
    """Every source extractor yields batches for a given watermark.

    ``since`` is an exclusive lower bound on the source watermark. ``None``
    means a full extraction. Implementations must be side-effect free and safe
    to re-run: idempotency is enforced by the loader via ``_row_hash``.
    """

    source: str

    def extract(self, since: datetime | None = None) -> Iterable[Batch]:
        """Yield batches of canonicalized rows."""
        ...
