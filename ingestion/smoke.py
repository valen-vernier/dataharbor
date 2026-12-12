"""End-to-end smoke summary for a populated DataHarbor warehouse.

The module prints row counts per layer, the data-quality summary and the mart
reconciliation, then exits non-zero if a required table is missing or empty or
if any check fails. It backs ``make smoke`` and the Docker Compose CI gate.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from ingestion.config import get_settings
from ingestion.dq import DataQualityRunner, summarize

LAYER_TABLES: dict[str, tuple[str, ...]] = {
    "raw": (
        "customers",
        "orders",
        "payments",
        "products",
        "stores",
        "inventory_snapshot",
        "product_catalog",
    ),
    "staging": (
        "stg_api__product_catalog",
        "stg_erp__inventory_snapshot",
        "stg_erp__stores",
        "stg_files__customers",
        "stg_files__orders",
        "stg_files__payments",
        "stg_files__products",
        "stg_products__versions",
        "stg_seed__exchange_rates_daily",
        "stg_seed__holidays",
    ),
    "core": (
        "dim_currency",
        "dim_customer",
        "dim_date",
        "dim_product",
        "dim_store",
        "fact_inventory_snapshot",
        "fact_payments",
        "fact_sales",
    ),
    "marts": (
        "mart_cohort_retention",
        "mart_customer_rfm",
        "mart_inventory",
        "mart_product_abc",
        "mart_product_margin",
        "mart_sales_currency",
        "mart_sales_daily",
        "mart_sales_monthly",
    ),
}

REQUIRED_NON_EMPTY: tuple[tuple[str, str], ...] = (
    ("raw", "orders"),
    ("raw", "customers"),
    ("raw", "products"),
    ("core", "fact_sales"),
    ("core", "dim_customer"),
    ("core", "dim_product"),
    ("marts", "mart_sales_daily"),
    ("marts", "mart_sales_currency"),
)


@dataclass(frozen=True)
class TableCount:
    """Row count for one table; ``rows`` is ``None`` when the table is absent."""

    layer: str
    table: str
    rows: int | None


def sanitize_url(url: str) -> str:
    """Return ``url`` without credentials so it is safe to print."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    netloc = f"{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def count_table(
    conn: psycopg.Connection[dict[str, Any]],
    layer: str,
    table: str,
) -> int | None:
    """Count rows in ``layer.table`` or return ``None`` when it does not exist."""
    cur = conn.execute("select to_regclass(%s) as reg", (f"{layer}.{table}",))
    row = cur.fetchone()
    if row is None:
        return None
    if row["reg"] is None:
        return None
    cur = conn.execute(
        sql.SQL("select count(*) as rows from {}").format(sql.Identifier(layer, table))
    )
    counted = cur.fetchone()
    return int(counted["rows"]) if counted is not None else None


def collect_counts(conn: psycopg.Connection[dict[str, Any]]) -> list[TableCount]:
    """Count every table registered in ``LAYER_TABLES``."""
    return [
        TableCount(layer, table, count_table(conn, layer, table))
        for layer, tables in LAYER_TABLES.items()
        for table in tables
    ]


def main(argv: list[str] | None = None) -> int:
    """Print the smoke summary and return a process exit code."""
    parser = argparse.ArgumentParser(description="Print a DataHarbor smoke summary.")
    parser.parse_args(argv)
    url = get_settings().transform_url

    with psycopg.connect(url, row_factory=dict_row) as conn:
        counts = collect_counts(conn)

    missing = [count for count in counts if count.rows is None]
    empty = [
        count
        for count in counts
        if count.rows == 0 and (count.layer, count.table) in REQUIRED_NON_EMPTY
    ]

    print("DataHarbor smoke summary")
    print(f"warehouse: {sanitize_url(url)}")
    current_layer = None
    for count in counts:
        if count.layer != current_layer:
            current_layer = count.layer
            print(f"\n[{current_layer}]")
        label = "MISSING" if count.rows is None else f"{count.rows:,} rows"
        print(f"  {count.table:<32} {label}")

    results = DataQualityRunner(url).run()
    summary = summarize(results)
    print("\n[data quality]")
    for result in results:
        print(
            f"  {result.status:<4} {result.check_name}: "
            f"{result.observed or ''} (expected {result.expected or ''})"
        )
    print(f"\nDQ status: {summary['status']} {summary['counts']}")
    if missing:
        print("\nMissing tables: " + ", ".join(f"{c.layer}.{c.table}" for c in missing))
    if empty:
        print("Empty required tables: " + ", ".join(f"{c.layer}.{c.table}" for c in empty))

    ok = summary["status"] == "success" and not missing and not empty
    print("\nSMOKE OK" if ok else "\nSMOKE FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
