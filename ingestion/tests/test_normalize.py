"""Unit tests for value normalization."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ingestion.normalize import (
    NormalizationError,
    cuit_is_valid,
    format_decimal,
    normalize_column,
    normalize_value,
    parse_date,
    parse_decimal,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1234.56", Decimal("1234.56")),
        ("1234,56", Decimal("1234.56")),
        ("1.234,56", Decimal("1234.56")),
        ("1,234.56", Decimal("1234.56")),
        ("$ 1.234,50", Decimal("1234.50")),
        ("-12", Decimal("-12")),
    ],
)
def test_parse_decimal_handles_locale_formats(raw: str, expected: Decimal) -> None:
    assert parse_decimal(raw) == expected


def test_parse_decimal_rejects_garbage() -> None:
    with pytest.raises(NormalizationError):
        parse_decimal("abc")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2024-01-31", date(2024, 1, 31)),
        ("31/01/2024", date(2024, 1, 31)),
        ("31-01-2024", date(2024, 1, 31)),
        ("2024/01/31", date(2024, 1, 31)),
    ],
)
def test_parse_date_handles_mixed_formats(raw: str, expected: date) -> None:
    assert parse_date(raw) == expected


def test_parse_date_rejects_invalid() -> None:
    with pytest.raises(NormalizationError):
        parse_date("not-a-date")


def test_decimal_format_is_canonical() -> None:
    assert format_decimal(Decimal("10.500")) == "10.5"
    assert format_decimal(Decimal("10")) == "10"


def test_cuit_checksum() -> None:
    assert cuit_is_valid("20123456786")
    assert not cuit_is_valid("20123456787")
    assert not cuit_is_valid("123")


def test_normalize_value_types() -> None:
    assert normalize_value("  hola   mundo ", "string") == "hola mundo"
    assert normalize_value("1.234,50", "decimal") == "1234.5"
    assert normalize_value("31/01/2024", "date") == "2024-01-31"
    assert normalize_value("si", "boolean") == "true"
    assert normalize_value("20-12345678-6", "cuit") == "20123456786"
    assert normalize_value("", "string") is None


def test_normalize_column() -> None:
    assert normalize_column("Order ID") == "order_id"
    assert normalize_column("Año") == "ano"
    assert normalize_column("  CUIT/DNI ") == "cuit_dni"
