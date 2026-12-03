"""Row-level normalization shared by all extractors."""

from __future__ import annotations

import re
from typing import Any

from ingestion.contracts.schema import SourceContract
from ingestion.models import RejectedRow
from ingestion.normalize import NormalizationError, clean_text, normalize_value


def normalize_row(
    raw: dict[str, Any], contract: SourceContract
) -> tuple[dict[str, Any] | None, RejectedRow | None]:
    """Normalize one raw row according to its contract.

    Returns ``(row, None)`` on success or ``(None, rejected)`` on failure.
    Extra columns allowed by the contract are kept as cleaned text so they can
    be profiled and land in the raw layer without being lost.
    """
    row: dict[str, Any] = {}
    contract_names = {column.name for column in contract.columns}

    for column in contract.columns:
        value = raw.get(column.name)
        try:
            normalized = normalize_value(value, column.type)
        except NormalizationError as exc:
            return None, RejectedRow(
                row=raw,
                reason="INVALID_TYPE",
                details={"column": column.name, "error": str(exc)},
            )

        if normalized is None:
            if column.required and not column.nullable:
                return None, RejectedRow(
                    row=raw,
                    reason="NULL_NOT_ALLOWED",
                    details={"column": column.name},
                )
            row[column.name] = None
            continue

        if column.pattern and not re.match(column.pattern, normalized):
            return None, RejectedRow(
                row=raw,
                reason="PATTERN_MISMATCH",
                details={"column": column.name, "pattern": column.pattern, "value": normalized},
            )
        row[column.name] = normalized

    if contract.allow_extra_columns:
        for key, value in raw.items():
            if key in contract_names:
                continue
            try:
                row[key] = clean_text(value)
            except Exception:
                row[key] = None

    return row, None
