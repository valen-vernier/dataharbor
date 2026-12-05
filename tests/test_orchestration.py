"""Tests for Dagster graph discovery, file detection and definitions."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("dagster")

from orchestration.dbt_graph import discover_dbt_graph
from orchestration.resources import (
    AlertResource,
    changed_files,
    snapshot_files,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_dbt_graph_discovers_models_seeds_and_dependencies() -> None:
    nodes = {node.name: node for node in discover_dbt_graph(PROJECT_ROOT / "dbt")}

    assert len([node for node in nodes.values() if node.kind == "model"]) == 26
    assert nodes["currencies"].kind == "seed"
    assert nodes["dim_currency"].dependencies == ("currencies",)
    assert {
        "stg_files__orders",
        "dim_customer",
        "dim_product",
        "dim_store",
        "dim_currency",
    } <= set(nodes["fact_sales"].dependencies)
    assert "raw.orders" in nodes["stg_files__orders"].dependencies


def test_dbt_graph_rejects_unresolved_refs(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "broken.sql").write_text(
        "select * from {{ ref('does_not_exist') }}",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="unresolved refs"):
        discover_dbt_graph(tmp_path)


def test_file_snapshot_detects_new_and_changed_files(tmp_path: Path) -> None:
    first = tmp_path / "orders_01.csv"
    first.write_text("id\n1\n", encoding="utf-8")
    baseline = snapshot_files(tmp_path)

    assert changed_files({}, baseline) == ["orders_01.csv"]

    second = tmp_path / "payments_01.csv"
    second.write_text("id\n2\n", encoding="utf-8")
    current = snapshot_files(tmp_path)
    assert changed_files(baseline, current) == ["payments_01.csv"]

    os.utime(
        first,
        ns=(current["orders_01.csv"] + 1_000_000_000, current["orders_01.csv"] + 1_000_000_000),
    )
    assert changed_files(current, snapshot_files(tmp_path)) == ["orders_01.csv"]


def test_alert_resource_uses_log_channel_when_unconfigured() -> None:
    alerts = AlertResource(meta_url="")

    assert alerts.send(run_id="run-1", severity="warning", subject="test", body="body") == ["log"]


def test_definitions_expose_expected_assets_jobs_and_schedules() -> None:
    from orchestration.definitions import defs

    graph = defs.resolve_asset_graph()
    keys = {key.to_user_string() for key in graph.get_all_asset_keys()}

    assert {
        "raw/orders",
        "stg_files__orders",
        "fact_sales",
        "mart_sales_daily",
        "data_quality",
        "dbt_monthly_backfill",
    } <= keys
    assert {job.name for job in defs.jobs or []} == {
        "daily_pipeline",
        "monthly_dbt_backfill",
    }
    assert {schedule.name for schedule in defs.schedules or []} == {"daily_pipeline_schedule"}
    assert {sensor.name for sensor in defs.sensors or []} == {
        "incoming_file_sensor",
        "pipeline_failure_alerts",
    }
