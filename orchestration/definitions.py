"""Dagster code location for DataHarbor."""

from __future__ import annotations

from pathlib import Path

from dagster import Definitions

from ingestion.config import get_settings
from orchestration.assets import (
    data_quality,
    dbt_assets,
    dbt_monthly_backfill,
    raw_tables,
)
from orchestration.jobs import daily_pipeline_job, monthly_dbt_backfill_job
from orchestration.resources import (
    AlertResource,
    DataHarborResource,
    DbtProjectResource,
    FileDropResource,
)
from orchestration.schedules import daily_pipeline_schedule
from orchestration.sensors import incoming_file_sensor, pipeline_failure_alerts

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_settings = get_settings()

dataharbor = DataHarborResource(
    tenant=_settings.tenant,
    admin_url=_settings.admin_url,
    ingest_url=_settings.ingest_url,
    transform_url=_settings.transform_url,
    reader_url=_settings.reader_url,
    data_dir=str(_settings.data_dir),
    incoming_dir=str(_settings.incoming_dir),
    contracts_dir=str(_settings.contracts_dir),
    api_base_url=_settings.api_base_url,
    api_token=_settings.api_token,
    api_page_size=_settings.api_page_size,
    api_rate_limit_per_sec=_settings.api_rate_limit_per_sec,
    reconciliation_every_runs=_settings.reconciliation_every_runs,
)
files = FileDropResource(incoming_dir=str(_settings.incoming_dir))
dbt = DbtProjectResource(
    project_dir=str(PROJECT_ROOT / "dbt"),
    profiles_dir=str(PROJECT_ROOT / "dbt"),
)
alerts = AlertResource(
    meta_url=_settings.transform_url,
    webhook_url=_settings.alert_webhook_url,
    telegram_bot_token=_settings.telegram_bot_token,
    telegram_chat_id=_settings.telegram_chat_id,
    smtp_host=_settings.smtp_host,
    smtp_port=_settings.smtp_port,
    smtp_user=_settings.smtp_user,
    smtp_password=_settings.smtp_password,
    email_to=_settings.alert_email_to,
)

defs = Definitions(
    assets=[raw_tables, dbt_assets, data_quality, dbt_monthly_backfill],
    jobs=[daily_pipeline_job, monthly_dbt_backfill_job],
    schedules=[daily_pipeline_schedule],
    sensors=[incoming_file_sensor, pipeline_failure_alerts],
    resources={
        "dataharbor": dataharbor,
        "files": files,
        "dbt": dbt,
        "alerts": alerts,
    },
)


__all__ = ["defs"]
