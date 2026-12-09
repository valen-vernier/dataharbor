# Project facts

Verified against the local demo dataset on the `dh-test-pg` database at port
`55432`. Re-run the commands after changing the generator, ingestion, dbt models,
or test fixtures; do not edit the numbers by hand.

## Dataset sizes

The local warehouse and the GitHub Actions integration job use the same
deterministic dataset. The date is pinned so the independent golden snapshot and
the dbt output are reproducible.

| Context | Order lines | Months | Start | End | Seed | Orders | Payments | Customer rows | Product rows | Inventory rows |
|---------|------------:|-------:|-------|-----|-----:|-------:|---------:|--------------:|-------------:|---------------:|
| Local warehouse / CI integration | 3,000 | 12 | 2026-01-01 | 2026-12-07 | 42 | 1,560 | 1,867 | 5,945 | 1,143 | 21,600 |
| CI Python artifact | 2,000 | 12 | generated at run time | generated at run time | 42 | not measured | not measured | not measured | not measured | not measured |
| Docker Compose smoke defaults | 25,000 | 36 | generated at run time | generated at run time | 42 | 13,032 | 15,597 | 5,952 | 1,166 | 21,600 |
| Performance run (Phase 7) | 1,000,000 | 36 | 2024-01-01 | 2026-12-07 | 42 | 518,274 | 621,042 | 5,952 | 1,166 | 21,600 |

The 3,000-line dataset is generated with:

```powershell
python -m generator --order-lines 3000 --months 12 --end-date 2026-12-07 --out-dir data
```

The CI integration job uses the same command with `--end-date 2026-12-07`.
`DH_END_DATE` is optional in Compose and the Makefile; leaving it empty keeps the
default of `date.today()`.

The performance dataset is generated separately:

```powershell
python -m generator --order-lines 1000000 --months 36 --end-date 2026-12-07 --out-dir data/perf
```

## Docker Compose smoke

Verified on 2026-12-08 with the Compose defaults (25,000 order lines / 36
months / seed 42) and a fresh PostgreSQL volume. Ports were overridden to avoid
the local demo services; the images and pipeline commands were the normal ones.
The pipeline exit code was `0`.

- dbt: `PASS=167 WARN=0 ERROR=0 SKIP=0 TOTAL=167`.
- Metabase: `database=2 collection=5 cards=17 dashboards=5`.
- DQ: `13 pass, 1 warn, 0 fail`; the expected warning was
  `fact_sales_missing_dimensions flagged=276 total=25000` (1.104%).
- `core.fact_sales`: 25,000 rows, revenue ARS `1,780,938,459.08`, revenue
  USD `2,661,747.55`.
- `core.fact_payments`: 15,597 rows; `marts.mart_sales_daily`: 8,194 rows.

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

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m dbt.cli.main build --project-dir dbt --profiles-dir dbt
```

Result: `PASS=167 WARN=0 ERROR=0 SKIP=0 TOTAL=167`.

## Phase 7 performance run

Dataset: 1,000,000 order lines / 36 months / seed 42 / end date 2026-12-07,
loaded into `dataharbor_perf` on `localhost:55432`.

Load and build:

```powershell
python -m generator.load_erp --erp-dir data/perf/erp --database-url postgresql://postgres:postgres@localhost:55432/dataharbor_perf
python -m ingestion --all --incoming-dir data/perf/incoming
python -m dbt.cli.main deps --profiles-dir dbt
python -m dbt.cli.main run-operation create_fact_tables --profiles-dir dbt
python -m dbt.cli.main build --profiles-dir dbt
```

Ingestion: `ok: true`; 40 file batches; `rows_read=1,655,937`;
`rows_written=1,628,160`; `duplicates_skipped=27,777`; ERP stores 12 and
inventory 21,600; API 1,166 rows read/written.

dbt build: `PASS=167 WARN=0 ERROR=0 SKIP=0 TOTAL=167`.

Warehouse counts: `core.fact_sales=1,000,000`;
`core.fact_payments=621,042`; `core.fact_inventory_snapshot=21,600`;
`marts.mart_sales_daily=12,864`; `marts.mart_sales_monthly=432`;
`marts.mart_product_margin=28,800`.

`EXPLAIN (ANALYZE, BUFFERS)` timings (milliseconds, one warm-cache run):

| Query | Before | After fact indexes | After mart indexes |
|-------|-------:|-------------------:|-------------------:|
| Q1 full-year sales aggregate | 178.686 | 173.469 | 169.574 |
| Q2 selective `product_sk` | 145.968 | 4.879 | 5.477 |
| Q3 `order_id` lookup | 137.258 | 2.543 | 3.877 |
| Q4 store + month | 10.197 | 5.310 | 6.526 |
| Q5 payments by `order_id` | 81.389 | 2.609 | 1.996 |
| Q6 inventory product + store | 4.038 | 3.819 | 5.430 |
| Q7 daily dashboard range | 2.305 | 4.017 | 0.256 |
| Q8 monthly dashboard filter | 0.569 | 0.379 | 0.097 |
| Q9 product margin filter | 11.381 | 13.377 | 0.065 |

Raw plans and reproduction commands are in `docs/perf/README.md`. The final
index set is recorded in ADR 0010.

## Python and integration tests

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m pytest -o addopts="" -q
```

Result: `60 passed, 17 skipped`.

```powershell
python -m pytest -m integration -o addopts="" -q
```

Result: `18 passed, 59 deselected`.

The independent mart suite runs against the generated source files, not the
warehouse:

```powershell
python -m pytest -m integration tests/test_marts_independent.py -o addopts="" -q
```

Result: `9 passed`. Eight of eight marts are independently verified:

- `marts.mart_sales_daily`
- `marts.mart_sales_monthly`
- `marts.mart_sales_currency`
- `marts.mart_product_margin`
- `marts.mart_product_abc`
- `marts.mart_customer_rfm`
- `marts.mart_cohort_retention`
- `marts.mart_inventory`

The ninth test verifies that `tests/golden/marts.json` is produced by the
independent Python calculation in `tests/independent_marts.py`, not by the dbt
output.

## Data quality

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m ingestion.dq --all
```

Result:

```json
{"status": "success", "counts": {"pass": 13, "warn": 1, "fail": 0}}
```

The single warning is `fact_sales_missing_dimensions`: `flagged=36 total=3000`
(36 missing customers, 0 missing products). This is the seeded
`missing_customer_order` defect (`22` orders in the manifest). See
`docs/DATA_QUALITY.md`.

## Dagster orchestration

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m dagster definitions validate -m orchestration.definitions
```

Result: validation successful. The definitions expose 38 named asset specs:
7 raw tables, 3 dbt seeds, 26 dbt models, `data_quality` and
`dbt_monthly_backfill`. Jobs: `daily_pipeline`, `monthly_dbt_backfill`.
Schedules: `daily_pipeline_schedule`. Sensors: `incoming_file_sensor`,
`pipeline_failure_alerts`.

## Sales facts

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
docker exec dh-test-pg psql -U postgres -d dataharbor -P pager=off -c "select count(*) as rows, round(sum(amount_ars), 2) as revenue_ars, round(sum(amount_usd), 2) as revenue_usd, round(sum(cost_amount), 2) as cost_ars, round(sum(margin_amount), 2) as margin_ars, count(*) filter (where is_price_outlier) as price_outliers, count(*) filter (where is_negative_quantity) as negative_quantity, count(*) filter (where is_missing_customer) as missing_customer from core.fact_sales;"
```

| Metric | Value |
|--------|------:|
| `core.fact_sales` rows | 3,000 |
| Revenue ARS | 175,521,074.93 |
| Revenue USD | 216,990.03 |
| Cost ARS | 104,886,048.23 |
| Margin ARS | 70,635,026.70 |
| Price outliers | 25 |
| Negative-quantity lines | 19 |
| Missing-customer lines | 36 |

## Row counts by layer

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

PostgreSQL command:

```powershell
docker exec dh-test-pg psql -U postgres -d dataharbor -P pager=off -c "select 'raw.customers' as relation, count(*) from raw.customers union all select 'raw.products', count(*) from raw.products union all select 'raw.orders', count(*) from raw.orders union all select 'raw.payments', count(*) from raw.payments union all select 'raw.stores', count(*) from raw.stores union all select 'raw.inventory_snapshot', count(*) from raw.inventory_snapshot union all select 'raw.product_catalog', count(*) from raw.product_catalog union all select 'staging.stg_api__product_catalog', count(*) from staging.stg_api__product_catalog union all select 'staging.stg_erp__inventory_snapshot', count(*) from staging.stg_erp__inventory_snapshot union all select 'staging.stg_erp__stores', count(*) from staging.stg_erp__stores union all select 'staging.stg_files__customers', count(*) from staging.stg_files__customers union all select 'staging.stg_files__orders', count(*) from staging.stg_files__orders union all select 'staging.stg_files__payments', count(*) from staging.stg_files__payments union all select 'staging.stg_files__products', count(*) from staging.stg_files__products union all select 'staging.stg_products__versions', count(*) from staging.stg_products__versions union all select 'staging.stg_seed__exchange_rates_daily', count(*) from staging.stg_seed__exchange_rates_daily union all select 'staging.stg_seed__holidays', count(*) from staging.stg_seed__holidays union all select 'core.dim_currency', count(*) from core.dim_currency union all select 'core.dim_customer', count(*) from core.dim_customer union all select 'core.dim_date', count(*) from core.dim_date union all select 'core.dim_product', count(*) from core.dim_product union all select 'core.dim_store', count(*) from core.dim_store union all select 'core.fact_inventory_snapshot', count(*) from core.fact_inventory_snapshot union all select 'core.fact_payments', count(*) from core.fact_payments union all select 'core.fact_sales', count(*) from core.fact_sales union all select 'marts.mart_sales_daily', count(*) from marts.mart_sales_daily union all select 'marts.mart_sales_monthly', count(*) from marts.mart_sales_monthly union all select 'marts.mart_product_margin', count(*) from marts.mart_product_margin union all select 'marts.mart_product_abc', count(*) from marts.mart_product_abc union all select 'marts.mart_customer_rfm', count(*) from marts.mart_customer_rfm union all select 'marts.mart_cohort_retention', count(*) from marts.mart_cohort_retention union all select 'marts.mart_sales_currency', count(*) from marts.mart_sales_currency union all select 'marts.mart_inventory', count(*) from marts.mart_inventory order by 1;"
```

### Raw

| Relation | Rows |
|----------|-----:|
| `raw.customers` | 5,945 |
| `raw.products` | 1,143 |
| `raw.orders` | 3,000 |
| `raw.payments` | 1,867 |
| `raw.stores` | 12 |
| `raw.inventory_snapshot` | 21,600 |
| `raw.product_catalog` | 1,143 |

### Staging

| Relation | Rows |
|----------|-----:|
| `staging.stg_api__product_catalog` | 1,143 |
| `staging.stg_erp__inventory_snapshot` | 21,600 |
| `staging.stg_erp__stores` | 12 |
| `staging.stg_files__customers` | 5,945 |
| `staging.stg_files__orders` | 3,000 |
| `staging.stg_files__payments` | 1,867 |
| `staging.stg_files__products` | 1,143 |
| `staging.stg_products__versions` | 1,143 |
| `staging.stg_seed__exchange_rates_daily` | 7,306 |
| `staging.stg_seed__holidays` | 149 |

### Core

| Relation | Rows |
|----------|-----:|
| `core.dim_currency` | 2 |
| `core.dim_customer` | 5,946 |
| `core.dim_date` | 3,653 |
| `core.dim_product` | 1,144 |
| `core.dim_store` | 13 |
| `core.fact_inventory_snapshot` | 21,600 |
| `core.fact_payments` | 1,867 |
| `core.fact_sales` | 3,000 |

### Marts

| Relation | Rows |
|----------|-----:|
| `marts.mart_sales_daily` | 1,263 |
| `marts.mart_sales_monthly` | 144 |
| `marts.mart_sales_currency` | 12 |
| `marts.mart_product_margin` | 2,592 |
| `marts.mart_product_abc` | 781 |
| `marts.mart_customer_rfm` | 1,208 |
| `marts.mart_cohort_retention` | 156 |
| `marts.mart_inventory` | 8,789 |

## Static checks

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m ruff check .
python -m mypy
python -m sqlfluff lint dbt/models --dialect postgres
python -m pip check
```

Results: ruff clean; mypy `Success: no issues found in 52 source files`;
SQLFluff clean; pip check clean.

## Current-date checks

The pinned generation date does not bypass any check:

- `ingestion.dq.evaluate_freshness` is covered by tests for `pass` at 24h,
  `warn` at 25h and `fail` at 73h.
- `ingestion.dq.evaluate_volume` is covered by tests for insufficient history,
  stable history, a spike and a drop.
- `core.fact_sales` freshness uses `_loaded_at` written at load time, so it is
  independent of the generated order dates.
- `marts.mart_customer_rfm` derives its reference date from the dataset, not the
  wall clock.
- dbt source freshness is configured on `_loaded_at` (warn after 24h, error
  after 72h). It was executed locally against the 7 raw sources and passed
  7/7. As a negative check, `raw.orders._loaded_at` was temporarily aged by
  73h: dbt reported `ERROR STALE` and exited `1`; the timestamps were then
  restored and the run passed 7/7 again. Because `_loaded_at` is the ingestion
  timestamp, the generated-date pin cannot make stale inputs pass.
