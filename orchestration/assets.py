"""Dagster assets for raw ingestion, dbt models, DQ and monthly backfills."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from dagster import (
    AssetExecutionContext,
    AssetKey,
    AssetSpec,
    Failure,
    MaterializeResult,
    MetadataValue,
    MonthlyPartitionsDefinition,
    ResourceParam,
    asset,
    multi_asset,
)

from ingestion.dq import DataQualityRunner, persist_results, summarize
from ingestion.loaders.meta import MetaRepository, new_run_id
from ingestion.pipeline import IngestionPipeline
from orchestration.dbt_graph import DbtNode, discover_dbt_graph
from orchestration.resources import (
    AlertResource,
    DataHarborResource,
    DbtCommandError,
    DbtProjectResource,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = PROJECT_ROOT / "dbt"

RAW_TABLE_SOURCES = {
    "customers": "files.customers",
    "products": "files.products",
    "orders": "files.orders",
    "payments": "files.payments",
    "stores": "erp.stores",
    "inventory_snapshot": "erp.inventory_snapshot",
    "product_catalog": "api.product_catalog",
}

DBT_NODES: tuple[DbtNode, ...] = tuple(discover_dbt_graph(DBT_DIR))
DBT_ASSET_KEYS: tuple[AssetKey, ...] = tuple(AssetKey([node.name]) for node in DBT_NODES)
MONTHLY_PARTITIONS = MonthlyPartitionsDefinition(
    start_date="2020-01-01",
    timezone="America/Argentina/Buenos_Aires",
)


def _dependency_key(dependency: str) -> AssetKey:
    if dependency.startswith("raw."):
        return AssetKey(["raw", dependency.removeprefix("raw.")])
    return AssetKey([dependency])


def _dbt_spec(node: DbtNode) -> AssetSpec:
    return AssetSpec(
        key=AssetKey([node.name]),
        group_name=node.layer,
        deps=[_dependency_key(dependency) for dependency in node.dependencies],
        metadata={
            "dbt_layer": node.layer,
            "dbt_kind": node.kind,
            "dbt_path": node.path,
        },
    )


_RAW_SPECS = [
    AssetSpec(
        key=AssetKey(["raw", table]),
        group_name="raw",
        metadata={"source": source, "layer": "raw"},
    )
    for table, source in RAW_TABLE_SOURCES.items()
]
_DBT_SPECS = [_dbt_spec(node) for node in DBT_NODES]


@multi_asset(
    name="raw_tables",
    specs=_RAW_SPECS,
    can_subset=True,
    compute_kind="python",
)
def raw_tables(
    context: AssetExecutionContext,
    dataharbor: ResourceParam[DataHarborResource],
) -> Iterator[MaterializeResult]:
    """Land selected raw tables with the idempotent ingestion pipeline."""
    tables = sorted({key.path[-1] for key in context.selected_asset_keys})
    unknown = [table for table in tables if table not in RAW_TABLE_SOURCES]
    if unknown:
        raise Failure(f"unknown raw asset(s): {', '.join(unknown)}")

    sources = [RAW_TABLE_SOURCES[table] for table in tables]
    settings = dataharbor.to_settings()
    meta = MetaRepository(settings.ingest_url)
    run_id = new_run_id("orchestration.ingest")
    meta.start_run(
        run_id,
        "orchestration.ingest",
        {"tables": tables, "sources": sources, "trigger": context.run_id},
    )

    try:
        summary = IngestionPipeline(settings).run(sources=sources)
    except Exception as exc:
        meta.finish_run(run_id, "failed", details={"error": str(exc)})
        raise

    meta.finish_run(
        run_id,
        "success" if summary.ok else "failed",
        rows_read=sum(source.rows_read for source in summary.sources),
        rows_written=sum(source.rows_written for source in summary.sources),
        rows_rejected=sum(source.rows_rejected for source in summary.sources),
        details={"errors": summary.errors},
    )

    for table in tables:
        yield MaterializeResult(
            asset_key=AssetKey(["raw", table]),
            metadata={
                "pipeline_run_id": run_id,
                "source": RAW_TABLE_SOURCES[table],
                "summary": MetadataValue.json(summary.to_dict()),
            },
        )

    if not summary.ok:
        raise Failure(
            "ingestion failed: " + "; ".join(summary.errors),
            metadata={"pipeline_run_id": run_id},
        )


@multi_asset(
    name="dbt_assets",
    specs=_DBT_SPECS,
    compute_kind="dbt",
)
def dbt_assets(
    context: AssetExecutionContext,
    dataharbor: ResourceParam[DataHarborResource],
    dbt: ResourceParam[DbtProjectResource],
) -> Iterator[MaterializeResult]:
    """Build every dbt seed and model after the raw assets are materialized."""
    meta = MetaRepository(dataharbor.transform_url)
    run_id = new_run_id("dbt.build")
    meta.start_run(
        run_id,
        "dbt.build",
        {"trigger": context.run_id, "nodes": len(DBT_NODES)},
    )

    try:
        result = dbt.build()
    except DbtCommandError as exc:
        details = exc.result.to_dict()
        meta.finish_run(run_id, "failed", details={"error": str(exc), **details})
        raise Failure(
            f"dbt build failed: {exc}",
            metadata={"pipeline_run_id": run_id, "dbt": MetadataValue.json(details)},
        ) from exc
    except Exception as exc:
        meta.finish_run(run_id, "failed", details={"error": str(exc)})
        raise

    details = result.to_dict()
    meta.finish_run(
        run_id,
        "success",
        details={"nodes": len(DBT_NODES), **details},
    )
    context.log.info("dbt build completed in %ss", details["duration_seconds"])

    for node in DBT_NODES:
        yield MaterializeResult(
            asset_key=AssetKey([node.name]),
            metadata={
                "pipeline_run_id": run_id,
                "dbt_layer": node.layer,
                "dbt_kind": node.kind,
                "duration_seconds": result.duration_seconds,
            },
        )


def notify_quality_warnings(alerts: AlertResource, summary: dict[str, Any]) -> list[str]:
    """Send one warning alert when the DQ summary contains warnings."""
    counts = summary.get("counts", {})
    if not counts.get("warn", 0):
        return []
    warnings = [check for check in summary.get("checks", []) if check["status"] == "warn"]
    body = "\n".join(
        f"- {check['check_name']}: {check['observed']} expected {check['expected']}"
        for check in warnings
    )
    return alerts.send(
        run_id=summary.get("run_id"),
        severity="warning",
        subject=f"DataHarbor DQ warning: {len(warnings)} check(s)",
        body=body,
    )


@asset(
    name="data_quality",
    deps=list(DBT_ASSET_KEYS),
    group_name="quality",
    compute_kind="python",
)
def data_quality(
    context: AssetExecutionContext,
    dataharbor: ResourceParam[DataHarborResource],
    alerts: ResourceParam[AlertResource],
) -> MaterializeResult:
    """Run warehouse DQ checks and alert on warnings or failures."""
    settings = dataharbor.to_settings()
    runner = DataQualityRunner(settings.transform_url)
    results = runner.run()
    summary = summarize(results)
    run_id = persist_results(
        MetaRepository(settings.transform_url),
        results,
        summary,
        stage="dq.orchestrated",
        details={"trigger": context.run_id},
    )
    summary["run_id"] = run_id
    counts = summary["counts"]
    context.log.info("DQ summary for %s: %s", run_id, counts)

    notify_quality_warnings(alerts, summary)

    if counts.get("fail", 0):
        raise Failure(
            f"data quality failed: {counts['fail']} check(s)",
            metadata={
                "pipeline_run_id": run_id,
                "counts": MetadataValue.json(counts),
            },
        )

    return MaterializeResult(
        metadata={
            "pipeline_run_id": run_id,
            "status": summary["status"],
            "counts": MetadataValue.json(counts),
        }
    )


@asset(
    name="dbt_monthly_backfill",
    partitions_def=MONTHLY_PARTITIONS,
    deps=[AssetKey(["raw", table]) for table in RAW_TABLE_SOURCES],
    group_name="orchestration",
    compute_kind="dbt",
)
def dbt_monthly_backfill(
    context: AssetExecutionContext,
    dataharbor: ResourceParam[DataHarborResource],
    dbt: ResourceParam[DbtProjectResource],
) -> MaterializeResult:
    """Run a full dbt rebuild for a selected monthly partition."""
    meta = MetaRepository(dataharbor.transform_url)
    run_id = new_run_id("dbt.backfill")
    partition = context.partition_key
    meta.start_run(
        run_id,
        "dbt.backfill",
        {"trigger": context.run_id, "partition": partition, "scope": "full rebuild"},
    )

    try:
        result = dbt.build()
    except DbtCommandError as exc:
        details = exc.result.to_dict()
        meta.finish_run(
            run_id,
            "failed",
            details={"partition": partition, "error": str(exc), **details},
        )
        raise Failure(
            f"dbt backfill failed for {partition}: {exc}",
            metadata={"partition": partition, "dbt": MetadataValue.json(details)},
        ) from exc

    details = result.to_dict()
    meta.finish_run(
        run_id,
        "success",
        details={"partition": partition, "scope": "full rebuild", **details},
    )
    return MaterializeResult(
        metadata={
            "pipeline_run_id": run_id,
            "partition": partition,
            "scope": "full rebuild",
            "duration_seconds": result.duration_seconds,
        }
    )


__all__ = [
    "DBT_ASSET_KEYS",
    "DBT_NODES",
    "MONTHLY_PARTITIONS",
    "RAW_TABLE_SOURCES",
    "data_quality",
    "dbt_assets",
    "dbt_monthly_backfill",
    "notify_quality_warnings",
    "raw_tables",
]
