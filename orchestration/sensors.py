"""File-drop and run-failure sensors."""

from __future__ import annotations

import hashlib
import json

from dagster import (
    DefaultSensorStatus,
    ResourceParam,
    RunFailureSensorContext,
    RunRequest,
    SensorEvaluationContext,
    SkipReason,
    run_failure_sensor,
    sensor,
)

from orchestration.jobs import daily_pipeline_job
from orchestration.resources import AlertResource, FileDropResource, changed_files


@sensor(
    name="incoming_file_sensor",
    job=daily_pipeline_job,
    minimum_interval_seconds=30,
    default_status=DefaultSensorStatus.RUNNING,
    description="Trigger the daily pipeline when incoming CSV/XLSX files change.",
)
def incoming_file_sensor(
    context: SensorEvaluationContext,
    files: ResourceParam[FileDropResource],
) -> RunRequest | SkipReason:
    """Baseline existing files, then request a run for new or changed files."""
    current = files.snapshot()
    serialized = json.dumps(current, sort_keys=True)

    if context.cursor is None:
        context.update_cursor(serialized)
        return SkipReason("captured baseline for incoming files")

    try:
        previous = json.loads(context.cursor)
    except json.JSONDecodeError:
        previous = {}

    changed = changed_files(previous, current)
    context.update_cursor(serialized)
    if not changed:
        return SkipReason("no new or modified incoming files")

    fingerprint = hashlib.sha1(
        json.dumps({name: current[name] for name in changed}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return RunRequest(
        run_key=f"files-{fingerprint}",
        tags={
            "trigger": "file_drop",
            "changed_files": ",".join(changed),
        },
    )


@run_failure_sensor(
    name="pipeline_failure_alerts",
    minimum_interval_seconds=30,
    default_status=DefaultSensorStatus.RUNNING,
    description="Send an email/webhook/Telegram alert when a Dagster run fails.",
)
def pipeline_failure_alerts(
    context: RunFailureSensorContext,
    alerts: ResourceParam[AlertResource],
) -> None:
    """Notify the configured channels about any failed Dagster run."""
    run = context.dagster_run
    tags = ", ".join(f"{key}={value}" for key, value in sorted(run.tags.items())) or "none"
    body = f"Dagster run {run.run_id} failed.\nJob: {run.job_name}\nTags: {tags}\n"
    alerts.send(
        run_id=run.run_id,
        severity="error",
        subject=f"DataHarbor run failed: {run.job_name}",
        body=body,
    )


__all__ = ["incoming_file_sensor", "pipeline_failure_alerts"]
