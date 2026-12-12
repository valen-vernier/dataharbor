"""Reproduce the ADR 0011 BRIN-versus-B-tree date-index comparison.

Runs on the 1M-line performance database with partition pruning disabled and
parallel query off, using a one-month window. Disabling pruning is artificial:
it forces the planner to consider every child and isolates the date-index
behaviour that normal pruning hides. Five warm runs per index type; the median
is reported. PostgreSQL names child indexes from the partition and column, so
child sizes are summed through ``pg_inherits`` rather than by name pattern.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

import psycopg

CASES = [
    {
        "fact": "fact_sales",
        "parent": "core.fact_sales",
        "date_column": "order_date",
        "sql": (
            "select count(*) as lines, round(sum(amount_ars), 2) as revenue_ars "
            "from core.fact_sales "
            "where order_date >= date '2026-01-01' and order_date < date '2026-02-01'"
        ),
    },
    {
        "fact": "fact_payments",
        "parent": "core.fact_payments",
        "date_column": "payment_date",
        "sql": (
            "select count(*) as payments, round(sum(amount_ars), 2) as paid_ars "
            "from core.fact_payments "
            "where payment_date >= date '2026-01-01' and payment_date < date '2026-02-01'"
        ),
    },
    {
        "fact": "fact_inventory_snapshot",
        "parent": "core.fact_inventory_snapshot",
        "date_column": "snapshot_date",
        "sql": (
            "select count(*) as snapshots, round(sum(inventory_value), 2) as value_ars "
            "from core.fact_inventory_snapshot "
            "where snapshot_date >= date '2026-01-01' and snapshot_date < date '2026-02-01'"
        ),
    },
]


def explain_time(cur: psycopg.Cursor[Any], sql: str) -> float:
    """Return one EXPLAIN ANALYZE execution time in milliseconds."""
    cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
    payload = cur.fetchone()[0]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return float(payload[0]["Execution Time"])


def measure(cur: psycopg.Cursor[Any], sql: str, runs: int) -> list[float]:
    """Run one warm-up then ``runs`` measured executions."""
    explain_time(cur, sql)
    return [explain_time(cur, sql) for _ in range(runs)]


def child_index_stats(cur: psycopg.Cursor[Any], parent_index: str) -> tuple[int, int]:
    """Return (child index count, total child bytes) for a partitioned index."""
    cur.execute(
        "select count(*), coalesce(sum(pg_relation_size(i.inhrelid)), 0) "
        "from pg_inherits i "
        "where i.inhparent = ("
        "    select c.oid from pg_class c "
        "    join pg_namespace n on n.oid = c.relnamespace "
        "    where n.nspname = 'core' and c.relname = %s"
        ")",
        (parent_index,),
    )
    row = cur.fetchone()
    return int(row[0]), int(row[1])


def main() -> None:
    """Run the comparison and write JSON evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="postgresql://postgres:postgres@localhost:55432/dataharbor_perf",
    )
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    evidence: dict[str, Any] = {
        "window": "2026-01-01 to 2026-02-01",
        "runs": args.runs,
        "settings": {
            "enable_partition_pruning": "off",
            "max_parallel_workers_per_gather": 0,
            "jit": "off",
        },
        "facts": [],
    }

    with psycopg.connect(args.url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("set enable_partition_pruning = off")
        cur.execute("set max_parallel_workers_per_gather = 0")
        cur.execute("set jit = off")

        for case in CASES:
            fact = case["fact"]
            parent = case["parent"]
            date_column = case["date_column"]
            brin = f"{fact}_{date_column}_brin"
            btree = f"{fact}_{date_column}_btree_test"

            cur.execute(f"drop index if exists core.{brin}")
            cur.execute(f"drop index if exists core.{btree}")

            cur.execute(f"create index {brin} on {parent} using brin ({date_column})")
            cur.execute(f"analyze {parent}")
            child_count, child_bytes = child_index_stats(cur, brin)
            brin_times = measure(cur, case["sql"], args.runs)
            cur.execute(f"drop index core.{brin}")

            cur.execute(f"create index {btree} on {parent} ({date_column})")
            cur.execute(f"analyze {parent}")
            btree_times = measure(cur, case["sql"], args.runs)
            cur.execute(f"drop index core.{btree}")
            cur.execute(f"analyze {parent}")

            evidence["facts"].append(
                {
                    "fact": fact,
                    "brin_median_ms": round(statistics.median(brin_times), 3),
                    "brin_times_ms": [round(value, 3) for value in brin_times],
                    "btree_median_ms": round(statistics.median(btree_times), 3),
                    "btree_times_ms": [round(value, 3) for value in btree_times],
                    "brin_child_indexes": child_count,
                    "brin_child_bytes": child_bytes,
                }
            )

    payload = json.dumps(evidence, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
