"""Value normalization helpers (dates, decimals, CUIT/DNI, phone, encoding).

The extractors canonicalize values *before* they reach the raw layer so the
warehouse never has to guess between ``31/01/2024`` and ``2024-01-31`` or
between ``1.234,56`` and ``1234.56``. Raw remains append-only; it simply stores
canonical text values.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
_DATETIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%d/%m/%Y %H:%M:%S",
    "%Y-%m-%d",
    "%d/%m/%Y",
)

_WHITESPACE = re.compile(r"\s+")
_NON_DIGITS = re.compile(r"\D+")


class NormalizationError(ValueError):
    """Raised when a value cannot be normalized to its declared type."""


def clean_text(value: Any) -> str | None:
    """Trim, collapse internal whitespace and return ``None`` for empty values."""
    if value is None:
        return None
    text = _WHITESPACE.sub(" ", str(value)).strip()
    return text or None


def parse_decimal(value: Any) -> Decimal:
    """Parse a number that may use a decimal comma and/or thousands separator."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace("$", "").replace(" ", "")
    if not text:
        raise NormalizationError("empty number")
    has_comma = "," in text
    has_dot = "." in text
    if has_comma and has_dot:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif has_comma:
        text = text.replace(",", ".")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise NormalizationError(f"invalid number: {value!r}") from exc


def format_decimal(value: Decimal) -> str:
    """Canonical decimal string: no exponent, no trailing zeros."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def parse_date(value: Any) -> date:
    """Parse ISO or Argentine-style dates into a ``date``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        raise NormalizationError("empty date")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise NormalizationError(f"invalid date: {value!r}")


def parse_datetime(value: Any) -> datetime:
    """Parse ISO or Argentine-style datetimes into an aware-naive ``datetime``."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value).strip()
    if not text:
        raise NormalizationError("empty timestamp")
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise NormalizationError(f"invalid timestamp: {value!r}")


def normalize_cuit(value: Any) -> str:
    """Keep digits only; the checksum is validated later in SQL/dbt."""
    text = _NON_DIGITS.sub("", str(value))
    if not text:
        raise NormalizationError("empty cuit")
    return text


def normalize_dni(value: Any) -> str:
    """Keep digits only for DNI (no checksum)."""
    return normalize_cuit(value)


def normalize_phone(value: Any) -> str:
    """Normalize an Argentine phone number to ``+54 9 <area> <number>`` when possible.

    The function is intentionally conservative: if the digits do not resemble an
    Argentine mobile number it returns the digits unchanged rather than inventing
    a country code.
    """
    digits = _NON_DIGITS.sub("", str(value))
    if not digits:
        raise NormalizationError("empty phone")
    if digits.startswith("54"):
        digits = digits[2:]
    digits = digits.lstrip("0")
    if digits.startswith("9") and len(digits) >= 11:
        return f"+54 {digits[:1]} {digits[1:3]} {digits[3:]}"
    if len(digits) == 10:
        return f"+54 9 {digits[:2]} {digits[2:]}"
    return digits


def cuit_is_valid(value: str) -> bool:
    """Validate the Argentine CUIT check digit."""
    digits = _NON_DIGITS.sub("", value)
    if len(digits) != 11:
        return False
    weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    total = sum(int(d) * w for d, w in zip(digits[:10], weights, strict=True))
    check = 11 - (total % 11)
    check = 0 if check == 11 else 9 if check == 10 else check
    return int(digits[10]) == check


def normalize_value(value: Any, kind: str) -> str | None:
    """Normalize ``value`` according to a contract column type.

    Raises ``NormalizationError`` when the value is present but invalid.
    """
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    kind = kind.lower()
    if kind in {"string", "text", "email"}:
        return clean_text(value)
    if kind in {"integer", "int", "bigint"}:
        number = parse_decimal(value)
        if number != number.to_integral_value():
            raise NormalizationError(f"not an integer: {value!r}")
        return str(int(number))
    if kind in {"decimal", "number", "numeric", "float"}:
        return format_decimal(parse_decimal(value))
    if kind == "date":
        return parse_date(value).isoformat()
    if kind in {"timestamp", "datetime"}:
        return parse_datetime(value).isoformat(sep=" ")
    if kind in {"boolean", "bool"}:
        text = str(value).strip().lower()
        if text in {"true", "1", "yes", "y", "si", "sí"}:
            return "true"
        if text in {"false", "0", "no", "n"}:
            return "false"
        raise NormalizationError(f"not a boolean: {value!r}")
    if kind == "cuit":
        return normalize_cuit(value)
    if kind == "dni":
        return normalize_dni(value)
    if kind == "phone":
        return normalize_phone(value)
    return clean_text(value)


def normalize_column(name: str) -> str:
    """Normalize a source column name to snake_case ASCII."""
    text = _strip_accents(str(name)).strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def _strip_accents(value: str) -> str:
    import unicodedata

    return "".join(
        char
        for char in unicodedata.normalize("NFD", value)
        if unicodedata.category(char) != "Mn"
    )
