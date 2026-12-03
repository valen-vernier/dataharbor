"""Pre-load profiling, schema-drift detection and contract enforcement."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from ingestion.contracts.schema import SourceContract
from ingestion.models import Batch

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DIGITS = re.compile(r"^-?\d+$")
_DECIMAL = re.compile(r"^-?\d+(\.\d+)?$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")


@dataclass
class ColumnProfile:
    """Profile for one column in a batch."""

    name: str
    inferred_type: str
    null_count: int
    null_ratio: float
    distinct_count: int
    min_length: int | None
    max_length: int | None
    pattern: str
    samples: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Drift:
    """A difference between the contract/previous profile and the current batch."""

    column_name: str
    drift_type: str
    expected: str | None
    observed: str | None
    severity: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContractViolation:
    """A contract rule violated by a batch."""

    check: str
    detail: str
    severity: str


def _infer_type(values: list[str]) -> str:
    if not values:
        return "unknown"
    if all(value in {"true", "false"} for value in values):
        return "boolean"
    if all(_DIGITS.match(value) for value in values):
        return "integer"
    if all(_DECIMAL.match(value) for value in values):
        return "decimal"
    if all(_DATE.match(value) for value in values):
        return "date"
    if all(_TIMESTAMP.match(value) for value in values):
        return "timestamp"
    return "string"


def _pattern(values: list[str]) -> str:
    if not values:
        return "empty"
    if all(_EMAIL.match(value) for value in values):
        return "email"
    if all(_DIGITS.match(value) for value in values):
        return "digits"
    if all(_DATE.match(value) for value in values):
        return "iso_date"
    return "text"


def _decimal_ok(value: str) -> bool:
    try:
        Decimal(value)
        return True
    except (InvalidOperation, ValueError):
        return False


def profile_batch(batch: Batch) -> dict[str, ColumnProfile]:
    """Infer per-column type, null ratio, cardinality, length and pattern."""
    profiles: dict[str, ColumnProfile] = {}
    for column in batch.columns:
        values: list[str] = []
        nulls = 0
        for row in batch.rows:
            value = row.get(column)
            if value is None or value == "":
                nulls += 1
            else:
                values.append(str(value))
        distinct = len({str(row.get(column)) for row in batch.rows})
        lengths = [len(value) for value in values]
        profiles[column] = ColumnProfile(
            name=column,
            inferred_type=_infer_type(values),
            null_count=nulls,
            null_ratio=round(nulls / len(batch.rows), 6) if batch.rows else 0.0,
            distinct_count=distinct,
            min_length=min(lengths) if lengths else None,
            max_length=max(lengths) if lengths else None,
            pattern=_pattern(values),
            samples=values[:5],
        )
    return profiles


def detect_drift(
    batch: Batch,
    contract: SourceContract,
    profiles: dict[str, ColumnProfile],
    previous: dict[str, Any] | None,
) -> list[Drift]:
    """Compare current columns/types against the contract and the previous run."""
    drifts: list[Drift] = []
    expected = {column.name: column for column in contract.columns}
    actual = set(profiles)

    for name, column in expected.items():
        if name not in actual:
            drifts.append(
                Drift(
                    column_name=name,
                    drift_type="MISSING_COLUMN",
                    expected=column.type,
                    observed=None,
                    severity="error" if column.required else "warn",
                )
            )
        elif column.type != "string":
            inferred = profiles[name].inferred_type
            compatible = {
                "integer": {"integer"},
                "bigint": {"integer"},
                "decimal": {"integer", "decimal"},
                "numeric": {"integer", "decimal"},
                "number": {"integer", "decimal"},
                "float": {"integer", "decimal"},
                "date": {"date"},
                "timestamp": {"timestamp", "date"},
                "datetime": {"timestamp", "date"},
                "boolean": {"boolean"},
            }.get(column.type, set())
            if compatible and inferred not in compatible and inferred != "unknown":
                drifts.append(
                    Drift(
                        column_name=name,
                        drift_type="TYPE_CHANGED",
                        expected=column.type,
                        observed=inferred,
                        severity="error" if contract.on_drift == "fail" else "warn",
                    )
                )

    for name in actual - set(expected):
        drifts.append(
            Drift(
                column_name=name,
                drift_type="NEW_COLUMN",
                expected=None,
                observed=profiles[name].inferred_type,
                severity="info" if contract.allow_extra_columns else "warn",
            )
        )

    if previous:
        previous_columns = previous.get("columns", {})
        for name, profile in profiles.items():
            old = previous_columns.get(name)
            if old and old.get("inferred_type") != profile.inferred_type:
                drifts.append(
                    Drift(
                        column_name=name,
                        drift_type="TYPE_CHANGED",
                        expected=old.get("inferred_type"),
                        observed=profile.inferred_type,
                        severity="error" if contract.on_drift == "fail" else "warn",
                    )
                )
    return drifts


def validate_contract(
    batch: Batch,
    contract: SourceContract,
    profiles: dict[str, ColumnProfile],
) -> list[ContractViolation]:
    """Check required columns and per-column null-ratio limits."""
    violations: list[ContractViolation] = []
    for column in contract.columns:
        if column.required and column.name not in profiles:
            violations.append(
                ContractViolation(
                    check="required_column_present",
                    detail=f"missing required column {column.name!r}",
                    severity="error" if contract.on_drift == "fail" else "warn",
                )
            )
            continue
        profile = profiles.get(column.name)
        if profile and column.max_null_ratio < 1.0 and profile.null_ratio > column.max_null_ratio:
            violations.append(
                ContractViolation(
                    check="max_null_ratio",
                    detail=(
                        f"{column.name}: null ratio {profile.null_ratio:.3f} "
                        f"> {column.max_null_ratio:.3f}"
                    ),
                    severity="error" if contract.on_drift == "fail" else "warn",
                )
            )
    return violations
