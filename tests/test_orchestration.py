"""Tests for Dagster graph discovery, file detection and definitions."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("dagster")

from dagster import (
    DagsterEvent,
    DagsterEventType,
    DagsterInstance,
    DagsterRun,
    build_run_status_sensor_context,
    build_schedule_context,
    build_sensor_context,
)

from orchestration.assets import notify_quality_warnings
from orchestration.dbt_graph import discover_dbt_graph
from orchestration.resources import (
    AlertResource,
    FileDropResource,
    changed_files,
    snapshot_files,
)
from orchestration.schedules import daily_pipeline_schedule
from orchestration.sensors import incoming_file_sensor, pipeline_failure_alerts

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RecordingAlerts:
    """Capture alert calls without touching a delivery channel."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def send(self, **kwargs: object) -> list[str]:
        self.calls.append(kwargs)
        return ["log"]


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


def test_incoming_file_sensor_baselines_then_requests_changed_files(tmp_path: Path) -> None:
    first = tmp_path / "orders_01.csv"
    first.write_text("id\n1\n", encoding="utf-8")
    resources = {"files": FileDropResource(incoming_dir=str(tmp_path))}

    baseline_context = build_sensor_context(resources=resources)
    baseline = incoming_file_sensor.evaluate_tick(baseline_context)
    assert baseline.run_requests == []
    assert baseline.skip_message == "captured baseline for incoming files"

    second = tmp_path / "payments_01.csv"
    second.write_text("id\n2\n", encoding="utf-8")
    changed_context = build_sensor_context(cursor=baseline_context.cursor, resources=resources)
    changed = incoming_file_sensor.evaluate_tick(changed_context)
    assert len(changed.run_requests) == 1
    request = changed.run_requests[0]
    assert request.tags is not None
    assert request.tags["trigger"] == "file_drop"
    assert request.tags["changed_files"] == "payments_01.csv"

    unchanged_context = build_sensor_context(cursor=changed_context.cursor, resources=resources)
    unchanged = incoming_file_sensor.evaluate_tick(unchanged_context)
    assert unchanged.run_requests == []
    assert unchanged.skip_message == "no new or modified incoming files"


def test_pipeline_failure_sensor_uses_alert_resource() -> None:
    alerts = RecordingAlerts()
    event = DagsterEvent(DagsterEventType.RUN_FAILURE, job_name="daily_pipeline")
    run = DagsterRun(
        run_id="run-1",
        job_name="daily_pipeline",
        tags={"trigger": "test"},
    )
    context = build_run_status_sensor_context(
        sensor_name="pipeline_failure_alerts",
        dagster_event=event,
        dagster_instance=DagsterInstance.ephemeral(),
        dagster_run=run,
        resources={"alerts": alerts},
    )

    pipeline_failure_alerts(context)

    assert alerts.calls == [
        {
            "run_id": "run-1",
            "severity": "error",
            "subject": "DataHarbor run failed: daily_pipeline",
            "body": (
                "Dagster run run-1 failed.\n"
                "Job: daily_pipeline\n"
                "Tags: trigger=test\n"
            ),
        }
    ]


def test_quality_warning_alert_sends_one_warning() -> None:
    alerts = RecordingAlerts()
    summary = {
        "run_id": "dq-1",
        "counts": {"pass": 13, "warn": 1, "fail": 0},
        "checks": [
            {
                "check_name": "fact_sales_missing_dimensions",
                "status": "warn",
                "observed": 37,
                "expected": "<= 30",
            }
        ],
    }

    assert notify_quality_warnings(alerts, summary) == ["log"]
    assert alerts.calls == [
        {
            "run_id": "dq-1",
            "severity": "warning",
            "subject": "DataHarbor DQ warning: 1 check(s)",
            "body": "- fact_sales_missing_dimensions: 37 expected <= 30",
        }
    ]


def test_quality_warning_alert_is_silent_without_warnings() -> None:
    alerts = RecordingAlerts()

    assert notify_quality_warnings(alerts, {"counts": {"pass": 14, "warn": 0, "fail": 0}}) == []
    assert alerts.calls == []


def test_daily_schedule_targets_pipeline_at_six_art() -> None:
    context = build_schedule_context(
        scheduled_execution_time=datetime(2026, 1, 2, 6, 0, tzinfo=UTC)
    )

    request = daily_pipeline_schedule(context)

    assert request.run_key == "daily-20260102"
    assert request.tags == {"trigger": "daily_schedule"}
    assert daily_pipeline_schedule.cron_schedule == "0 6 * * *"
    assert daily_pipeline_schedule.execution_timezone == "America/Argentina/Buenos_Aires"
    assert daily_pipeline_schedule.job_name == "daily_pipeline"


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
