"""Warehouse data-quality checks with results persisted to ``meta.dq_results``."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from ingestion.config import get_settings
from ingestion.loaders.meta import MetaRepository, new_run_id


@dataclass(frozen=True)
class DqThresholds:
    """Tunable thresholds for the warehouse checks."""

    min_history: int = 5
    z_threshold: float = 3.0
    freshness_hours: int = 24
    missing_rate_warn: float = 0.01
    missing_rate_fail: float = 0.05


@dataclass
class CheckResult:
    """Outcome of a single data-quality check."""

    check_name: str
    layer: str
    status: str
    observed: str | None = None
    expected: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_name": self.check_name,
            "layer": self.layer,
            "status": self.status,
            "observed": self.observed,
            "expected": self.expected,
            "details": self.details,
        }


def evaluate_volume(
    history: list[int],
    current: int,
    *,
    min_history: int = 5,
    z_threshold: float = 3.0,
) -> CheckResult:
    """Compare the latest row volume with the previous successful runs."""
    if len(history) < min_history:
        return CheckResult(
            check_name="volume_anomaly",
            layer="meta",
            status="pass",
            observed=str(current),
            expected=f">= {min_history} previous runs",
            details={"reason": "insufficient history", "history": history},
        )

    mean = statistics.fmean(history)
    stdev = statistics.pstdev(history)
    z_score = (current - mean) / stdev if stdev else (0.0 if current == mean else math.inf)

    status = "fail" if abs(z_score) >= z_threshold else "pass"
    z_detail: float | str = "inf" if math.isinf(z_score) else round(z_score, 3)
    return CheckResult(
        check_name="volume_anomaly",
        layer="meta",
        status=status,
        observed=f"rows={current}",
        expected=f"mean={mean:.1f} stdev={stdev:.1f} z<{z_threshold}",
        details={"z_score": z_detail, "history": history, "current": current},
    )


def evaluate_freshness(
    loaded_at: datetime,
    *,
    now: datetime,
    freshness_hours: int = 24,
) -> CheckResult:
    """Grade the age of the latest fact load against the freshness threshold."""
    if loaded_at.tzinfo is None:
        loaded_at = loaded_at.replace(tzinfo=UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    hours = (now - loaded_at).total_seconds() / 3600
    if hours <= freshness_hours:
        status = "pass"
    elif hours <= freshness_hours * 3:
        status = "warn"
    else:
        status = "fail"
    return CheckResult(
        check_name="fact_sales_freshness",
        layer="core",
        status=status,
        observed=f"age_hours={hours:.1f}",
        expected=f"age_hours <= {freshness_hours}",
    )


def _status_for_ratio(value: float, warn: float, fail: float) -> str:
    if value > fail:
        return "fail"
    if value > warn:
        return "warn"
    return "pass"


class DataQualityRunner:
    """Run reconciliation, freshness and anomaly checks against the warehouse."""

    def __init__(self, url: str, thresholds: DqThresholds | None = None) -> None:
        self.url = url
        self.thresholds = thresholds or DqThresholds()

    def _query(self, sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with psycopg.connect(self.url, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def _scalar(self, sql: str, params: tuple[Any, ...] | None = None) -> Any:
        rows = self._query(sql, params)
        return next(iter(rows[0].values())) if rows else None

    def run(self) -> list[CheckResult]:
        """Execute every check; a failing query becomes a failed check."""
        checks: list[Callable[[], CheckResult | list[CheckResult]]] = [
            self.check_fact_not_empty,
            self.check_orphan_dimensions,
            self.check_missing_dimension_flags,
            self.check_missing_fx_rate,
            self.check_freshness,
            self.check_mart_reconciliation,
            self.check_inventory_reconciliation,
            self.check_volume_anomalies,
        ]
        results: list[CheckResult] = []
        for check in checks:
            try:
                result = check()
            except psycopg.Error as exc:
                result = CheckResult(
                    check_name=check.__name__.removeprefix("check_"),
                    layer="warehouse",
                    status="fail",
                    observed="error",
                    expected="query succeeds",
                    details={"error": str(exc).strip()},
                )
            results.extend(result if isinstance(result, list) else [result])
        return results

    def check_fact_not_empty(self) -> CheckResult:
        rows = int(self._scalar("select count(*) from core.fact_sales") or 0)
        return CheckResult(
            check_name="fact_sales_not_empty",
            layer="core",
            status="pass" if rows > 0 else "fail",
            observed=f"rows={rows}",
            expected="rows > 0",
        )

    def check_orphan_dimensions(self) -> CheckResult:
        orphans = int(
            self._scalar(
                """
                select count(*) from core.fact_sales as f
                where not exists (
                    select 1 from core.dim_customer as d
                    where d.customer_sk = f.customer_sk
                )
                or not exists (
                    select 1 from core.dim_product as d
                    where d.product_sk = f.product_sk
                )
                or not exists (
                    select 1 from core.dim_store as d
                    where d.store_sk = f.store_sk
                )
                or not exists (
                    select 1 from core.dim_currency as d
                    where d.currency_sk = f.currency_sk
                )
                """
            )
            or 0
        )
        return CheckResult(
            check_name="fact_sales_orphan_dimensions",
            layer="core",
            status="pass" if orphans == 0 else "fail",
            observed=f"orphans={orphans}",
            expected="orphans=0",
        )

    def check_missing_dimension_flags(self) -> CheckResult:
        row = self._query(
            """
            select
                count(*)::bigint as total,
                count(*) filter (where is_missing_customer)::bigint as missing_customer,
                count(*) filter (where is_missing_product)::bigint as missing_product
            from core.fact_sales
            """
        )[0]
        total = int(row["total"] or 0)
        missing = int(row["missing_customer"] or 0) + int(row["missing_product"] or 0)
        ratio = missing / total if total else 0.0
        return CheckResult(
            check_name="fact_sales_missing_dimensions",
            layer="core",
            status=_status_for_ratio(
                ratio, self.thresholds.missing_rate_warn, self.thresholds.missing_rate_fail
            ),
            observed=f"flagged={missing} total={total}",
            expected=f"ratio <= {self.thresholds.missing_rate_warn}",
            details={
                "missing_customer": int(row["missing_customer"] or 0),
                "missing_product": int(row["missing_product"] or 0),
            },
        )

    def check_missing_fx_rate(self) -> CheckResult:
        row = self._query(
            """
            select
                count(*)::bigint as total,
                count(*) filter (where is_missing_fx_rate)::bigint as missing
            from core.fact_sales
            """
        )[0]
        total = int(row["total"] or 0)
        missing = int(row["missing"] or 0)
        ratio = missing / total if total else 0.0
        return CheckResult(
            check_name="fact_sales_missing_fx_rate",
            layer="core",
            status=_status_for_ratio(
                ratio, self.thresholds.missing_rate_warn, self.thresholds.missing_rate_fail
            ),
            observed=f"flagged={missing} total={total}",
            expected=f"ratio <= {self.thresholds.missing_rate_warn}",
        )

    def check_freshness(self) -> CheckResult:
        loaded = self._scalar("select max(_loaded_at) from core.fact_sales")
        if loaded is None:
            return CheckResult(
                check_name="fact_sales_freshness",
                layer="core",
                status="fail",
                observed="no rows",
                expected=f"loaded within {self.thresholds.freshness_hours}h",
            )
        if isinstance(loaded, str):
            loaded = datetime.fromisoformat(loaded)
        return evaluate_freshness(
            loaded,
            now=datetime.now(UTC),
            freshness_hours=self.thresholds.freshness_hours,
        )

    def check_mart_reconciliation(self) -> CheckResult:
        row = self._query(
            """
            select
                (select round(sum(net_amount), 2) from core.fact_sales) as fact_revenue,
                (select round(sum(revenue), 2) from marts.mart_sales_daily) as daily_revenue,
                (select round(sum(revenue), 2) from marts.mart_product_margin) as product_revenue,
                (select round(sum(amount_ars), 2) from core.fact_sales) as fact_ars,
                (select round(sum(revenue_ars), 2) from marts.mart_sales_currency)
                    as currency_ars
            """
        )[0]
        mismatches = [
            name
            for name, left, right in (
                ("daily_revenue", row["fact_revenue"], row["daily_revenue"]),
                ("product_revenue", row["fact_revenue"], row["product_revenue"]),
                ("currency_ars", row["fact_ars"], row["currency_ars"]),
            )
            if left != right
        ]
        return CheckResult(
            check_name="marts_reconcile_facts",
            layer="marts",
            status="pass" if not mismatches else "fail",
            observed=f"mismatches={','.join(mismatches) or 'none'}",
            expected="marts == core facts",
            details={key: str(value) for key, value in row.items()},
        )

    def check_inventory_reconciliation(self) -> CheckResult:
        row = self._query(
            """
            with latest as (
                select
                    f.inventory_value,
                    row_number() over (
                        partition by p.product_id, st.store_id
                        order by f.snapshot_date desc
                    ) as row_num
                from core.fact_inventory_snapshot as f
                inner join core.dim_product as p on f.product_sk = p.product_sk
                inner join core.dim_store as st on f.store_sk = st.store_sk
                where p.product_id <> 'UNKNOWN' and st.store_id <> 'UNKNOWN'
            )
            select
                (select count(*) from latest where row_num = 1) as fact_rows,
                (select count(*) from marts.mart_inventory) as mart_rows,
                (select round(sum(inventory_value), 2) from latest where row_num = 1)
                    as fact_value,
                (select round(sum(inventory_value), 2) from marts.mart_inventory)
                    as mart_value
            """
        )[0]
        ok = row["fact_rows"] == row["mart_rows"] and row["fact_value"] == row["mart_value"]
        return CheckResult(
            check_name="inventory_reconciles_latest",
            layer="marts",
            status="pass" if ok else "fail",
            observed=f"fact_rows={row['fact_rows']} mart_rows={row['mart_rows']}",
            expected="latest snapshots == mart_inventory",
            details={key: str(value) for key, value in row.items()},
        )

    def check_volume_anomalies(self) -> list[CheckResult]:
        rows = self._query(
            """
            select
                stage,
                (started_at at time zone 'UTC')::date as run_date,
                sum(rows_written)::bigint as rows_written
            from meta.pipeline_runs
            where stage like 'ingest.%' and status = 'success'
            group by stage, run_date
            order by stage, run_date desc
            """
        )
        volumes: dict[str, list[int]] = {}
        for row in rows:
            volumes.setdefault(row["stage"], []).append(int(row["rows_written"]))

        results: list[CheckResult] = []
        for stage in sorted(volumes):
            daily = volumes[stage]
            result = evaluate_volume(
                daily[1:],
                daily[0],
                min_history=self.thresholds.min_history,
                z_threshold=self.thresholds.z_threshold,
            )
            result.check_name = f"volume_anomaly:{stage}"
            results.append(result)
        if not results:
            results.append(
                CheckResult(
                    check_name="volume_anomaly",
                    layer="meta",
                    status="pass",
                    observed="no ingest runs",
                    expected="at least one ingest run",
                )
            )
        return results


def summarize(results: list[CheckResult]) -> dict[str, Any]:
    """Aggregate results and derive the pipeline run status."""
    counts = {"pass": 0, "warn": 0, "fail": 0}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    status = "failed" if counts["fail"] else "success"
    return {"status": status, "counts": counts, "checks": [r.to_dict() for r in results]}


def persist_results(
    meta: MetaRepository,
    results: list[CheckResult],
    summary: dict[str, Any],
    *,
    stage: str = "dq",
    details: dict[str, Any] | None = None,
) -> str:
    """Persist check results and the enclosing pipeline run; return its run id."""
    run_id = new_run_id(stage)
    meta.start_run(run_id, stage, {"checks": len(results), **(details or {})})
    for result in results:
        meta.save_dq_result(
            run_id,
            result.check_name,
            result.layer,
            result.status,
            result.observed,
            result.expected,
            result.details,
        )
    meta.finish_run(
        run_id,
        summary["status"],
        details={"counts": summary["counts"], "dq_run_id": run_id, **(details or {})},
    )
    return run_id


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(description="Run DataHarbor data-quality checks.")
    parser.add_argument("--all", action="store_true", help="Run every check (default)")
    parser.add_argument("--no-persist", action="store_true", help="Do not write meta.dq_results")
    parser.add_argument("--min-history", type=int, default=5)
    parser.add_argument("--z-threshold", type=float, default=3.0)
    parser.add_argument("--freshness-hours", type=int, default=24)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run checks, persist them and print a JSON summary."""
    args = parse_args(argv)
    settings = get_settings()
    thresholds = DqThresholds(
        min_history=args.min_history,
        z_threshold=args.z_threshold,
        freshness_hours=args.freshness_hours,
    )
    runner = DataQualityRunner(settings.transform_url, thresholds)
    results = runner.run()
    summary = summarize(results)

    if not args.no_persist:
        summary["run_id"] = persist_results(
            MetaRepository(settings.transform_url),
            results,
            summary,
        )

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
