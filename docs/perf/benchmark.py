"""Measure the Q1-Q9 performance workload with warm and cold medians.

Warm mode runs one warm-up plus N measured executions per query. Cold mode
restarts the PostgreSQL container before each measured execution, which clears
shared buffers and the PostgreSQL process cache. The host OS page cache is not
cleared; this is a database-process cold run, not a filesystem cache flush.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_QUERY_FILE = ROOT / "docs" / "perf" / "explain-queries.sql"
DEFAULT_URL = "postgresql://postgres:postgres@localhost:55432/dataharbor_perf"


def load_queries(path: Path) -> list[dict[str, str]]:
    """Parse the labelled SQL file into id, name and executable SQL."""
    text = path.read_text(encoding="utf-8")
    blocks = text.split("\\echo === ")[1:]
    queries: list[dict[str, str]] = []
    for block in blocks:
        header, _, body = block.partition("\n")
        name = header.strip()
        query_id = name.split(" ", 1)[0]
        sql = body.strip()
        if sql.startswith("EXPLAIN (ANALYZE, BUFFERS)"):
            sql = sql.split("\n", 1)[1].strip()
        sql = sql.rstrip().rstrip(";")
        queries.append({"id": query_id, "name": name, "sql": sql})
    if len(queries) != 9:
        raise ValueError(f"expected 9 queries, found {len(queries)}")
    return queries


def explain(url: str, sql: str) -> dict[str, Any]:
    """Return the first JSON plan for one EXPLAIN ANALYZE execution."""
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        payload = cur.fetchone()[0]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return payload[0]


def walk(node: dict[str, Any]) -> Any:
    """Yield every node in a JSON plan tree."""
    yield node
    for child in node.get("Plans", []):
        yield from walk(child)


def summarise(plan: dict[str, Any]) -> dict[str, Any]:
    """Collect node types and index names from a plan tree."""
    nodes = list(walk(plan["Plan"]))
    indexes = sorted({str(node["Index Name"]) for node in nodes if "Index Name" in node})
    return {
        "node_types": dict(Counter(str(node["Node Type"]) for node in nodes)),
        "indexes": indexes,
    }


def wait_ready(url: str, timeout: float = 60.0) -> None:
    """Wait until a restarted database accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(url, connect_timeout=2):
                return
        except psycopg.OperationalError:
            time.sleep(0.5)
    raise TimeoutError("database did not become ready after restart")


def restart(container: str, url: str) -> None:
    """Restart the container and wait for PostgreSQL."""
    subprocess.run(
        ["docker", "restart", container],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_ready(url)


def warm_runs(url: str, queries: list[dict[str, str]], runs: int) -> dict[str, Any]:
    """Warm each query once, then collect measured executions."""
    results: dict[str, Any] = {}
    with psycopg.connect(url, autocommit=True):
        for query in queries:
            explain(url, query["sql"])
            times = [explain(url, query["sql"])["Execution Time"] for _ in range(runs)]
            results[query["id"]] = {
                "times_ms": times,
                "median_ms": round(statistics.median(times), 3),
                "plan": summarise(explain(url, query["sql"])),
            }
    return results


def cold_runs(
    url: str, queries: list[dict[str, str]], runs: int, container: str
) -> dict[str, Any]:
    """Restart PostgreSQL before every measured execution."""
    results: dict[str, Any] = {}
    for query in queries:
        times: list[float] = []
        plan: dict[str, Any] = {}
        for _ in range(runs):
            restart(container, url)
            explained = explain(url, query["sql"])
            times.append(explained["Execution Time"])
            plan = summarise(explained)
        results[query["id"]] = {
            "times_ms": times,
            "median_ms": round(statistics.median(times), 3),
            "plan": plan,
        }
    return results


def main() -> None:
    """Run the benchmark and print JSON evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--query-file", type=Path, default=DEFAULT_QUERY_FILE)
    parser.add_argument("--warm-runs", type=int, default=5)
    parser.add_argument("--cold-runs", type=int, default=3)
    parser.add_argument("--container", default="dh-test-pg")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    queries = load_queries(args.query_file)
    evidence = {
        "query_file": str(args.query_file.relative_to(ROOT)),
        "database_url": args.url.replace("postgres:postgres", "***:***"),
        "warm_runs": args.warm_runs,
        "cold_runs": args.cold_runs,
        "cold_definition": "PostgreSQL container restarted before each run; OS cache not flushed",
        "queries": [],
    }

    warm = warm_runs(args.url, queries, args.warm_runs)
    cold = cold_runs(args.url, queries, args.cold_runs, args.container)
    for query in queries:
        query_id = query["id"]
        evidence["queries"].append(
            {
                **query,
                "warm": warm[query_id],
                "cold": cold[query_id],
            }
        )

    payload = json.dumps(evidence, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
