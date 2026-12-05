"""Asset jobs for the daily pipeline and monthly dbt rebuilds."""

from __future__ import annotations

from dagster import AssetSelection, define_asset_job

daily_pipeline_job = define_asset_job(
    name="daily_pipeline",
    selection=AssetSelection.all() - AssetSelection.groups("orchestration"),
    description="Ingest every raw source, build dbt, then run warehouse DQ checks.",
)

monthly_dbt_backfill_job = define_asset_job(
    name="monthly_dbt_backfill",
    selection=AssetSelection.assets("dbt_monthly_backfill"),
    description="Rebuild dbt for a selected month using the latest raw data.",
)


__all__ = ["daily_pipeline_job", "monthly_dbt_backfill_job"]
