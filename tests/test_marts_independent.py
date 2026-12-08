"""Golden tests calculated independently from the generated source files."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests.independent_marts import expected_marts, golden_snapshot

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]


def _normalise(row: dict[str, Any]) -> dict[str, Any]:
    normalised: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, Decimal):
            normalised[key] = str(value)
        elif isinstance(value, date):
            normalised[key] = value.isoformat()
        else:
            normalised[key] = value
    return normalised


def _project(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> list[dict[str, Any]]:
    return [_normalise({column: row[column] for column in columns}) for row in rows]


@pytest.fixture(scope="session")
def expected() -> dict[str, list[dict[str, object]]]:
    return expected_marts(ROOT)


def test_golden_snapshot_matches_independent_calculation() -> None:
    golden = json.loads((ROOT / "tests" / "golden" / "marts.json").read_text(encoding="utf-8"))
    assert golden == golden_snapshot(ROOT)


def test_sales_daily_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "order_date",
        "date_sk",
        "store_id",
        "order_count",
        "order_line_count",
        "units",
        "gross_revenue",
        "revenue",
        "margin",
        "margin_pct",
        "revenue_ars",
        "revenue_usd",
    )
    actual = query(
        """
        select
            order_date, date_sk, store_id, order_count, order_line_count, units,
            gross_revenue, revenue, margin, margin_pct, revenue_ars, revenue_usd
        from marts.mart_sales_daily
        order by order_date, store_id
        """
    )
    assert _project(actual, columns) == _project(expected["mart_sales_daily"], columns)


def test_sales_monthly_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "month_start",
        "month_yyyymm",
        "year",
        "month",
        "month_sort",
        "store_id",
        "order_count",
        "units",
        "revenue",
        "margin",
        "margin_pct",
        "avg_ticket",
        "revenue_ars",
        "revenue_usd",
    )
    actual = query(
        """
        select
            month_start, month_yyyymm, year, month, month_sort, store_id,
            order_count, units, revenue, margin, margin_pct, avg_ticket,
            revenue_ars, revenue_usd
        from marts.mart_sales_monthly
        order by month_start, store_id
        """
    )
    assert _project(actual, columns) == _project(expected["mart_sales_monthly"], columns)


def test_sales_currency_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "month_yyyymm",
        "year",
        "month",
        "month_name",
        "order_count",
        "revenue_ars_denominated",
        "revenue_usd_denominated_ars",
        "revenue_ars",
        "revenue_usd",
        "usd_share",
    )
    actual = query(
        """
        select
            month_yyyymm, year, month, month_name, order_count,
            revenue_ars_denominated, revenue_usd_denominated_ars, revenue_ars,
            revenue_usd, usd_share
        from marts.mart_sales_currency
        order by month_yyyymm
        """
    )
    assert _project(actual, columns) == _project(expected["mart_sales_currency"], columns)


def test_product_margin_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "product_id",
        "month_yyyymm",
        "order_count",
        "units",
        "revenue",
        "cost",
        "margin",
        "margin_pct",
        "avg_unit_cost",
    )
    actual = query(
        """
        select
            product_id, month_yyyymm, order_count, units, revenue, cost, margin,
            margin_pct, avg_unit_cost
        from marts.mart_product_margin
        order by product_id, month_yyyymm
        """
    )
    assert _project(actual, columns) == _project(expected["mart_product_margin"], columns)


def test_product_abc_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "product_id",
        "revenue",
        "units",
        "order_count",
        "revenue_rank",
        "total_revenue",
        "revenue_share",
        "cumulative_share",
        "abc_class",
    )
    actual = query(
        """
        select
            product_id, revenue, units, order_count, revenue_rank, total_revenue,
            revenue_share, cumulative_share, abc_class
        from marts.mart_product_abc
        order by revenue_rank
        """
    )
    assert _project(actual, columns) == _project(expected["mart_product_abc"], columns)


def test_customer_rfm_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "customer_id",
        "reference_date",
        "last_order_date",
        "recency_days",
        "frequency",
        "monetary",
        "recency_score",
        "frequency_score",
        "monetary_score",
        "rfm_cell",
        "rfm_total",
        "segment_label",
    )
    actual = query(
        """
        select
            customer_id, reference_date, last_order_date, recency_days, frequency,
            monetary, recency_score, frequency_score, monetary_score, rfm_cell,
            rfm_total, segment_label
        from marts.mart_customer_rfm
        order by customer_id
        """
    )
    assert _project(actual, columns) == _project(expected["mart_customer_rfm"], columns)


def test_cohort_retention_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "cohort_month",
        "cohort_size",
        "month_offset",
        "retained_customers",
        "retention_pct",
    )
    actual = query(
        """
        select cohort_month, cohort_size, month_offset, retained_customers, retention_pct
        from marts.mart_cohort_retention
        order by cohort_month, month_offset
        """
    )
    assert _project(actual, columns) == _project(expected["mart_cohort_retention"], columns)


def test_inventory_matches_independent_calculation(
    query: Callable[..., list[dict[str, Any]]],
    expected: dict[str, list[dict[str, object]]],
) -> None:
    columns = (
        "snapshot_date",
        "product_id",
        "sku",
        "product_name",
        "category",
        "store_id",
        "store_name",
        "city",
        "province",
        "quantity_on_hand",
        "unit_cost",
        "inventory_value",
        "is_out_of_stock",
        "needs_reorder",
    )
    actual = query(
        """
        select
            snapshot_date, product_id, sku, product_name, category, store_id,
            store_name, city, province, quantity_on_hand, unit_cost,
            inventory_value, is_out_of_stock, needs_reorder
        from marts.mart_inventory
        order by product_id, store_id
        """
    )
    assert _project(actual, columns) == _project(expected["mart_inventory"], columns)
