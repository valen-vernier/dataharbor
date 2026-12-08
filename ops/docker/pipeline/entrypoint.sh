#!/usr/bin/env bash
# One-shot demo pipeline: generate -> load ERP -> ingest -> dbt build -> DQ.
set -euo pipefail

cd /app

echo "==> Waiting for PostgreSQL"
python - <<'PY'
import os, time, psycopg
url = os.environ["DH_ADMIN_URL"]
for attempt in range(60):
    try:
        with psycopg.connect(url, connect_timeout=3):
            print("postgres ready")
            break
    except Exception as exc:  # noqa: BLE001
        if attempt == 59:
            raise
        time.sleep(2)
PY

echo "==> Generating synthetic dataset"
END_DATE_ARGS=()
if [[ -n "${DH_END_DATE:-}" ]]; then
  END_DATE_ARGS+=(--end-date "${DH_END_DATE}")
fi
python -m generator \
  --order-lines "${DH_ORDER_LINES:-25000}" \
  --months "${DH_MONTHS:-36}" \
  --seed "${DH_SEED:-42}" \
  --out-dir /app/data \
  "${END_DATE_ARGS[@]}"

echo "==> Seeding mock ERP"
python -m generator.load_erp --erp-dir /app/data/erp

echo "==> Running ingestion"
python -m ingestion --all

echo "==> Building dbt models"
cd /app/dbt
dbt deps --profiles-dir .
dbt run-operation create_fact_tables --profiles-dir .
dbt build --profiles-dir .

echo "==> Running Python data-quality checks"
cd /app
python -m ingestion.dq --all

echo "==> Refreshing BI read-only views / dashboard provisioning"
python -m bi.provision --all

echo "==> Demo pipeline finished"
