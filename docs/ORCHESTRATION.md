# Orchestration

Dagster is the control plane for DataHarbor. The code location is
`orchestration/definitions.py`; it exposes assets, jobs, a daily schedule, a
file-drop sensor, a run-failure sensor and the resources shared by them.

## Asset graph

The graph has 38 assets:

- 7 `raw/<table>` assets backed by the idempotent ingestion pipeline;
- 3 dbt seed assets (`currencies`, `exchange_rates`, `arg_holidays`);
- 26 dbt model assets discovered from `ref()` and `source()` calls;
- `data_quality`, which runs the Python DQ checks after the dbt assets;
- `dbt_monthly_backfill`, the partitioned rebuild asset.

`orchestration/dbt_graph.py` derives model dependencies from the dbt project
files. This keeps definitions loading fast and does not require a compiled dbt
manifest or a database connection. The `orchestration` extra pins
`protobuf>=5,<6` because dbt-core requires protobuf 5 while Dagster accepts
both 5 and 7.

The daily job selects every asset except the `orchestration` group, so a daily
run is:

```text
raw -> seeds -> staging -> core -> marts -> data_quality
```

## Jobs and schedules

- `daily_pipeline`: ingests all raw sources, runs `dbt build`, then runs DQ.
- `daily_pipeline_schedule`: daily at `06:00` in
  `America/Argentina/Buenos_Aires`.
- `monthly_dbt_backfill`: one run per month partition, starting at
  `2020-01-01`. It performs a full dbt rebuild against the latest raw data.

To backfill one month locally:

```powershell
python -m dagster asset materialize -m orchestration.definitions `
  --select dbt_monthly_backfill --partition 2026-01-01
```

## File sensor

`incoming_file_sensor` checks the drop folder every 30 seconds. Its first
evaluation records a baseline and does not trigger a run. Later new or modified
CSV/XLSX files trigger `daily_pipeline` with a deterministic `run_key`.

## Resources

- `DataHarborResource`: environment-backed connection URLs, paths and API
  settings.
- `FileDropResource`: drop-folder snapshot used by the sensor.
- `DbtProjectResource`: runs `dbt deps` when needed,
  `dbt run-operation create_fact_tables`, then `dbt build`.
- `AlertResource`: records every attempt in `meta.alerts` and delivers through
  any configured SMTP, webhook or Telegram channel.

## Observability and alerts

Each orchestrated raw, dbt, backfill and DQ execution writes to
`meta.pipeline_runs`. DQ rows go to `meta.dq_results`; alerts go to
`meta.alerts`.

- DQ warnings send a warning alert but do not fail the run.
- DQ failures raise a Dagster `Failure`; the run-failure sensor sends an error
  alert.
- Any failed Dagster run is reported by `pipeline_failure_alerts`.
- If no external channel is configured, the alert is logged and persisted with
  channel `log`, so the demo needs no credentials.

Configure channels with the `DH_SMTP_*`, `DH_ALERT_EMAIL_TO`,
`DH_ALERT_WEBHOOK_URL`, `DH_TELEGRAM_BOT_TOKEN` and `DH_TELEGRAM_CHAT_ID`
variables from `.env.example`.

## Local validation

```powershell
$env:DAGSTER_HOME="$env:TEMP\dataharbor-dagster"
New-Item -ItemType Directory -Force -Path $env:DAGSTER_HOME
python -m dagster definitions validate -m orchestration.definitions
```

The Docker Compose stack starts the UI with:

```bash
dagster dev -h 0.0.0.0 -p 3001 -f orchestration/definitions.py
```

Open `http://localhost:3001` after `docker compose up --build`.
