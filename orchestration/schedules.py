"""Daily schedule for the end-to-end DataHarbor pipeline."""

from __future__ import annotations

from dagster import DefaultScheduleStatus, RunRequest, ScheduleEvaluationContext, schedule

from orchestration.jobs import daily_pipeline_job


@schedule(
    name="daily_pipeline_schedule",
    cron_schedule="0 6 * * *",
    execution_timezone="America/Argentina/Buenos_Aires",
    job=daily_pipeline_job,
    default_status=DefaultScheduleStatus.RUNNING,
    description="Run ingestion, dbt and DQ every day at 06:00 ART.",
)
def daily_pipeline_schedule(context: ScheduleEvaluationContext) -> RunRequest:
    """Request one daily pipeline run."""
    return RunRequest(
        run_key=f"daily-{context.scheduled_execution_time:%Y%m%d}",
        tags={"trigger": "daily_schedule"},
    )


__all__ = ["daily_pipeline_schedule"]
