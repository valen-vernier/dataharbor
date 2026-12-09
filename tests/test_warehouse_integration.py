"""End-to-end assertions against the populated demo warehouse."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
RAW_TABLES = (
    "customers",
    "products",
    "orders",
    "payments",
    "stores",
    "inventory_snapshot",
    "product_catalog",
)


def _query_one(query: Callable[..., list[dict[str, Any]]], sql: str) -> dict[str, Any]:
    return query(sql)[0]


def test_scd2_versions_do_not_overlap(
    query: Callable[..., list[dict[str, Any]]],
) -> None:
    for table, key in (("dim_customer", "customer_id"), ("dim_product", "product_id")):
        overlaps = _query_one(
            query,
            f"""
            with ordered as (
                select
                    {key},
                    valid_from,
                    valid_to,
                    lag(valid_to) over (
                        partition by {key} order by valid_from
                    ) as previous_valid_to
                from core.{table}
                where {key} <> 'UNKNOWN'
            )
            select count(*) as overlaps
            from ordered
            where previous_valid_to >= valid_from
            """,
        )["overlaps"]
        current = _query_one(
            query,
            f"""
            select count(*) as invalid
            from (
                select {key}, count(*) filter (where is_current) as current_rows
                from core.{table}
                where {key} <> 'UNKNOWN'
                group by {key}
            ) as counts
            where current_rows <> 1
            """,
        )["invalid"]
        assert overlaps == 0, f"{table} has overlapping SCD2 versions"
        assert current == 0, f"{table} must have exactly one current version per key"


def test_facts_and_marts_are_populated(
    query: Callable[..., list[dict[str, Any]]],
) -> None:
    row = _query_one(
        query,
        """
        select
            (select count(*) from core.fact_sales) as sales,
            (select count(*) from core.fact_payments) as payments,
            (select count(*) from core.fact_inventory_snapshot) as inventory,
            (select count(*) from marts.mart_sales_daily) as daily,
            (select count(*) from marts.mart_sales_monthly) as monthly,
            (select count(*) from marts.mart_customer_rfm) as rfm,
            (select count(*) from marts.mart_cohort_retention) as cohort,
            (select count(*) from marts.mart_inventory) as latest_inventory
        """,
    )
    assert row["sales"] > 0
    assert row["payments"] > 0
    assert row["inventory"] > 0
    for key in ("daily", "monthly", "rfm", "cohort", "latest_inventory"):
        assert row[key] > 0, f"{key} mart is empty"


def test_ingestion_is_idempotent(
    query: Callable[..., list[dict[str, Any]]],
) -> None:
    before = {
        table: _query_one(query, f"select count(*) as rows from raw.{table}")["rows"]
        for table in RAW_TABLES
    }
    result = subprocess.run(
        [sys.executable, "-m", "ingestion", "--all"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    after = {
        table: _query_one(query, f"select count(*) as rows from raw.{table}")["rows"]
        for table in RAW_TABLES
    }
    assert after == before


def test_seeded_defects_are_detected(
    query: Callable[..., list[dict[str, Any]]],
) -> None:
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    defects = manifest["defects"]

    fact = _query_one(
        query,
        """
        select
            count(*) filter (where is_negative_quantity) as negative,
            count(*) filter (where is_price_outlier) as outliers,
            count(*) filter (where is_missing_customer) as missing_customers
        from core.fact_sales
        """,
    )
    assert fact["negative"] == defects["negative_quantity"]["count"]
    assert fact["outliers"] == defects["price_outlier"]["count"]
    assert fact["missing_customers"] >= defects["missing_customer_order"]["count"]

    invalid_cuits = _query_one(
        query,
        """
        select count(*) as invalid
        from core.dim_customer
        where customer_id <> 'UNKNOWN' and not cuit_valid
        """,
    )["invalid"]
    assert invalid_cuits >= defects["invalid_cuit"]["count"]

    changed_products = _query_one(
        query,
        """
        select count(*) as changed
        from (
            select product_id
            from core.dim_product
            where product_id <> 'UNKNOWN'
            group by product_id
            having count(distinct category) > 1
        ) as changed
        """,
    )["changed"]
    assert changed_products > 0, "SCD2 product category changes were not preserved"

    typed = _query_one(
        query,
        """
        select
            count(*) filter (where order_date is null) as null_dates,
            count(*) filter (where unit_price is null) as null_prices
        from staging.stg_files__orders
        """,
    )
    assert typed["null_dates"] == 0
    assert typed["null_prices"] == 0

    raw = _query_one(
        query,
        """
        select
            count(*) as rows,
            count(distinct (_source, _row_hash)) as unique_rows
        from raw.orders
        """,
    )
    staging_lines = _query_one(query, "select count(*) as rows from staging.stg_files__orders")[
        "rows"
    ]
    resend = ROOT / "data" / "incoming" / "orders_2026-07_resend.csv"
    original = ROOT / "data" / "incoming" / "orders_2026-07.csv"
    assert resend.read_bytes() == original.read_bytes()
    assert raw["rows"] == raw["unique_rows"], "duplicate resend rows reached raw.orders"
    assert raw["rows"] == staging_lines


def test_marts_match_golden_snapshot(
    query: Callable[..., list[dict[str, Any]]],
) -> None:
    golden = json.loads((ROOT / "tests" / "golden" / "marts.json").read_text(encoding="utf-8"))
    fact = _query_one(
        query,
        """
        select
            count(*) as rows,
            round(sum(amount_ars), 2) as revenue_ars,
            round(sum(amount_usd), 2) as revenue_usd
        from core.fact_sales
        """,
    )
    assert {
        "rows": fact["rows"],
        "revenue_ars": str(fact["revenue_ars"]),
        "revenue_usd": str(fact["revenue_usd"]),
    } == golden["fact_sales"]

    monthly = query(
        """
        select
            month_yyyymm as month,
            round(sum(revenue), 2) as revenue,
            round(sum(revenue_ars), 2) as revenue_ars,
            sum(order_count) as order_count
        from marts.mart_sales_monthly
        group by 1
        order by 1
        """
    )
    actual = [
        {
            "month": row["month"],
            "revenue": str(row["revenue"]),
            "revenue_ars": str(row["revenue_ars"]),
            "order_count": row["order_count"],
        }
        for row in monthly
    ]
    assert actual == golden["mart_sales_monthly"]
