# Project facts

Verified against the local demo dataset (seed `42`, 3,000 order lines) on the
`dh-test-pg` database at port `55432`. Re-run the commands after changing the
generator, dbt models, or ingestion code; do not edit the numbers by hand.

## Environment used

```powershell
$env:POSTGRES_HOST="localhost"
$env:POSTGRES_PORT="55432"
$env:POSTGRES_DB="dataharbor"
$env:DH_DBT_USER="dh_transform"
$env:DH_DBT_PASSWORD="transform_pw"

$env:DH_ADMIN_URL="postgresql://postgres:postgres@localhost:55432/dataharbor"
$env:DH_INGEST_URL="postgresql://dh_ingest:ingest_pw@localhost:55432/dataharbor"
$env:DH_TRANSFORM_URL="postgresql://dh_transform:transform_pw@localhost:55432/dataharbor"
$env:DH_READER_URL="postgresql://dh_reader:reader_pw@localhost:55432/dataharbor"
$env:DH_API_BASE_URL="http://localhost:8099"
$env:DH_API_TOKEN="demo-token"
```

## dbt build

```powershell
python -m dbt.cli.main build --project-dir dbt --profiles-dir dbt
```

Result: `PASS=167 WARN=0 ERROR=0 SKIP=0 TOTAL=167`.

## Python and integration tests

```powershell
python -m pytest -o addopts="" -q
```

Result: `58 passed` (53 pipeline/integration tests + 5 orchestration tests).

The six independent source-data mart tests:

```powershell
python -m pytest tests/test_marts_independent.py -o addopts="" -q
```

Result: `6 passed`.

Covered by independent calculations:

- `marts.mart_sales_daily`
- `marts.mart_sales_monthly`
- `marts.mart_product_margin`
- `marts.mart_product_abc`
- `marts.mart_customer_rfm`
- `marts.mart_cohort_retention`

Not covered by independent calculations (covered by dbt/reconciliation checks):

- `marts.mart_sales_currency`
- `marts.mart_inventory`

## Data quality

```powershell
python -m ingestion.dq --all
```

Result:

```json
{"status": "success", "counts": {"pass": 13, "warn": 1, "fail": 0}}
```

The single warning is the expected `fact_sales_missing_dimensions` warning.
See `docs/DATA_QUALITY.md`.

## Dagster orchestration

```powershell
python -m dagster definitions validate -m orchestration.definitions
```

Result: definitions valid. The asset graph resolves 38 assets: 7 raw tables,
3 dbt seeds, 26 dbt models, `data_quality` and `dbt_monthly_backfill`.

A full local materialization of `group:raw`, `group:staging`, `group:core`,
`group:marts`, `group:seeds` and `group:quality` completed with `RUN_SUCCESS`.
The dbt step ran `PASS=167 WARN=0 ERROR=0 SKIP=0`, and the orchestrated DQ step
returned `counts={"pass":13,"warn":1,"fail":0}`.

Partitioned backfill for `2026-01-01`:

```powershell
python -m dagster asset materialize -m orchestration.definitions `
  --select dbt_monthly_backfill --partition 2026-01-01
```

Result: `RUN_SUCCESS`; the backfill asset materialized in 37.36s.

The raw asset writes outer run metadata with stage `orchestration.ingest`, not
`ingest.*`, so DQ volume checks only see the seven source extraction stages.

## Sales facts

```powershell
docker exec dh-test-pg psql -U postgres -d dataharbor -P pager=off -c "select count(*) as rows, round(sum(net_amount), 2) as revenue, round(sum(amount_ars), 2) as revenue_ars, count(*) filter (where is_price_outlier) as price_outliers, count(*) filter (where is_negative_quantity) as negative_quantity, count(*) filter (where is_missing_customer) as missing_customer from core.fact_sales;"
```

| Metric | Value |
|--------|------:|
| `core.fact_sales` rows | 3,000 |
| Revenue | 237,384,408.65 |
| Revenue ARS | 43,463,234,341.26 |
| Price outliers | 20 |
| Negative-quantity lines | 19 |
| Missing-customer lines | 37 |

## Row counts by layer

PostgreSQL command:

```powershell
docker exec dh-test-pg psql -U postgres -d dataharbor -P pager=off -c "select 'raw.customers' as relation, count(*) from raw.customers union all select 'raw.products', count(*) from raw.products union all select 'raw.orders', count(*) from raw.orders union all select 'raw.payments', count(*) from raw.payments union all select 'raw.stores', count(*) from raw.stores union all select 'raw.inventory_snapshot', count(*) from raw.inventory_snapshot union all select 'raw.product_catalog', count(*) from raw.product_catalog union all select 'staging.stg_api__product_catalog', count(*) from staging.stg_api__product_catalog union all select 'staging.stg_erp__inventory_snapshot', count(*) from staging.stg_erp__inventory_snapshot union all select 'staging.stg_erp__stores', count(*) from staging.stg_erp__stores union all select 'staging.stg_files__customers', count(*) from staging.stg_files__customers union all select 'staging.stg_files__orders', count(*) from staging.stg_files__orders union all select 'staging.stg_files__payments', count(*) from staging.stg_files__payments union all select 'staging.stg_files__products', count(*) from staging.stg_files__products union all select 'staging.stg_products__versions', count(*) from staging.stg_products__versions union all select 'staging.stg_seed__exchange_rates_daily', count(*) from staging.stg_seed__exchange_rates_daily union all select 'staging.stg_seed__holidays', count(*) from staging.stg_seed__holidays union all select 'core.dim_currency', count(*) from core.dim_currency union all select 'core.dim_customer', count(*) from core.dim_customer union all select 'core.dim_date', count(*) from core.dim_date union all select 'core.dim_product', count(*) from core.dim_product union all select 'core.dim_store', count(*) from core.dim_store union all select 'core.fact_inventory_snapshot', count(*) from core.fact_inventory_snapshot union all select 'core.fact_payments', count(*) from core.fact_payments union all select 'core.fact_sales', count(*) from core.fact_sales union all select 'marts.mart_sales_daily', count(*) from marts.mart_sales_daily union all select 'marts.mart_sales_monthly', count(*) from marts.mart_sales_monthly union all select 'marts.mart_product_margin', count(*) from marts.mart_product_margin union all select 'marts.mart_product_abc', count(*) from marts.mart_product_abc union all select 'marts.mart_customer_rfm', count(*) from marts.mart_customer_rfm union all select 'marts.mart_cohort_retention', count(*) from marts.mart_cohort_retention union all select 'marts.mart_sales_currency', count(*) from marts.mart_sales_currency union all select 'marts.mart_inventory', count(*) from marts.mart_inventory order by 1;"
```

### Raw

| Relation | Rows |
|----------|-----:|
| `raw.customers` | 5,940 |
| `raw.products` | 1,145 |
| `raw.orders` | 3,000 |
| `raw.payments` | 1,886 |
| `raw.stores` | 12 |
| `raw.inventory_snapshot` | 21,600 |
| `raw.product_catalog` | 1,145 |

### Staging

| Relation | Rows |
|----------|-----:|
| `staging.stg_api__product_catalog` | 1,145 |
| `staging.stg_erp__inventory_snapshot` | 21,600 |
| `staging.stg_erp__stores` | 12 |
| `staging.stg_files__customers` | 5,940 |
| `staging.stg_files__orders` | 3,000 |
| `staging.stg_files__payments` | 1,886 |
| `staging.stg_files__products` | 1,145 |
| `staging.stg_products__versions` | 1,145 |
| `staging.stg_seed__exchange_rates_daily` | 7,306 |
| `staging.stg_seed__holidays` | 149 |

### Core

| Relation | Rows |
|----------|-----:|
| `core.dim_currency` | 2 |
| `core.dim_customer` | 5,941 |
| `core.dim_date` | 3,653 |
| `core.dim_product` | 1,146 |
| `core.dim_store` | 13 |
| `core.fact_inventory_snapshot` | 21,600 |
| `core.fact_payments` | 1,886 |
| `core.fact_sales` | 3,000 |

### Marts

| Relation | Rows |
|----------|-----:|
| `marts.mart_sales_daily` | 1,244 |
| `marts.mart_sales_monthly` | 144 |
| `marts.mart_product_margin` | 2,595 |
| `marts.mart_product_abc` | 785 |
| `marts.mart_customer_rfm` | 1,207 |
| `marts.mart_cohort_retention` | 156 |
| `marts.mart_sales_currency` | 12 |
| `marts.mart_inventory` | 8,789 |

## Static checks

```powershell
python -m ruff check .
python -m mypy
python -m sqlfluff lint dbt/models --dialect postgres
```

Results: ruff clean; mypy `Success: no issues found in 44 source files`;
SQLFluff clean.
