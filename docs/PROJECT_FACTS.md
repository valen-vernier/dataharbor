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
| Docker Compose smoke defaults | 25,000 | 36 | generated at run time | generated at run time | 42 | 13,053 | 15,610 | 5,952 | 1,167 | 21,600 |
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

Verified on 2026-12-12 with the Compose defaults (25,000 order lines / 36
months / seed 42) and a fresh PostgreSQL volume. The pipeline exited `0` and the
CI gate runs `python -m ingestion.smoke`, which prints the layer counts and the
data-quality summary and fails the job if a required table is missing or empty.

- `SMOKE OK`; DQ `13 pass, 1 warn, 0 fail`. The expected warning is
  `fact_sales_missing_dimensions flagged=276 total=25000` (1.104%).
- `core.fact_sales`: 25,000 rows; `core.fact_payments`: 15,610 rows;
  `marts.mart_sales_daily`: 8,235 rows; `marts.mart_sales_monthly`: 432 rows.
- Raw counts: `orders` 25,000, `payments` 15,610, `products` 1,167,
  `customers` 5,952, `inventory_snapshot` 21,600.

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

## Continuous integration

Verified on 2026-12-12 against `HEAD` `e9f5005` (GitHub Actions run
`48938891760`); every job passed:

| Job | Evidence |
|-----|----------|
| Python lint, types, unit tests | ruff clean, mypy `53 source files`, `64 passed, 18 deselected` |
| Integration (Postgres) | `18 passed` with `0 skipped`; dbt `PASS=168`; Metabase `database=2 collection=5 cards=17 dashboards=5` |
| sqlfluff + dbt parse | SQLFluff clean, dbt parse ok |
| Docker build | image built |
| Docker Compose smoke | pipeline exit `0`; `SMOKE OK`; DQ `13 pass, 1 warn, 0 fail` |
| Secret scan | gitleaks clean on the pushed range (5 commits) and on full history (42 commits) |

The integration step fails the job when any test is skipped
(`grep -qE "[0-9]+ skipped"`), so environment-gated `pytest.skip` branches cannot
hide coverage loss. The secret-scan job checks out with `fetch-depth: 0`, runs the
gitleaks action for the pushed range, and then runs
`gitleaks detect --source . --log-opts=--all` so the whole history is covered.
Only the Node.js 20 deprecation warnings remain.

## Assertion audit

Command:

```powershell
git log -p -- 'tests' 'ingestion/tests' 'generator/tests' 'dbt/tests' 'dbt/models' '*threshold*' |
  Select-String -Pattern '^-.*(assert|severity|threshold|error_if|warn_if|accepted_values)'
```

Result: no removed assertion, severity, threshold or dbt test configuration in
the repository history. The only `|| true` in CI is the best-effort dashboard
summary publisher, not a gate; there is no `continue-on-error`, `--exit-zero` or
`--no-verify`. Skip markers are environment gates (missing warehouse, missing
`DH_METABASE_URL`, missing `dagster`) and the integration job rejects any skip.
The Makefile `pipeline` target no longer appends `|| true` to the DQ step, so a
DQ `fail` exits non-zero; `tests/test_makefile.py` guards that recipe and
`ingestion/tests/test_dq.py` covers both the warning-only exit `0` and the
failing exit `1`.

## dbt build

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07.

```powershell
python -m dbt.cli.main build --project-dir dbt --profiles-dir dbt
```

Result: `PASS=168 WARN=0 ERROR=0 SKIP=0 TOTAL=168`.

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

dbt build: `PASS=168 WARN=0 ERROR=0 SKIP=0 TOTAL=168`.

Warehouse counts: `core.fact_sales=1,000,000`;
`core.fact_payments=621,042`; `core.fact_inventory_snapshot=21,600`;
`marts.mart_sales_daily=12,864`; `marts.mart_sales_monthly=432`;
`marts.mart_product_margin=28,800`.

Final `EXPLAIN (ANALYZE, BUFFERS)` medians (milliseconds, five warm runs and
three PostgreSQL-container-restart cold runs):

| Query | Warm median | Cold median | Index used |
|-------|------------:|------------:|------------|
| Q1 full-year sales aggregate | 134.340 | 182.512 | none; 12 pruned partitions sequential scan |
| Q2 selective `product_sk` | 3.325 | 4.862 | `fact_sales_*_product_sk_idx` |
| Q3 `order_id` lookup | 3.364 | 4.289 | `fact_sales_*_order_id_idx` |
| Q4 store + month | 5.099 | 13.695 | `fact_sales_202611_store_sk_order_date_idx` |
| Q5 payments by `order_id` | 2.768 | 4.437 | `fact_payments_*_order_id_idx` |
| Q6 inventory product + store | 3.612 | 4.185 | `fact_inventory_snapshot_*_product_sk_store_sk_snapshot_idx` |
| Q7 daily dashboard range | 0.245 | 0.373 | `mart_sales_daily_store_order_date_idx`; sub-ms noise-level |
| Q8 monthly dashboard filter | 0.224 | 0.323 | `mart_sales_monthly_store_month_idx`; sub-ms noise-level |
| Q9 product margin filter | 0.143 | 0.144 | `mart_product_margin_product_month_idx`; sub-ms noise-level |

Command:

```powershell
python docs/perf/benchmark.py --warm-runs 5 --cold-runs 3 --output docs/perf/benchmark-results.json
```

Raw runs, plans, historical single-run values and reproduction commands are in
`docs/perf/README.md` and `docs/perf/benchmark-results.json`. The retained index
set is recorded in ADR 0010. BRIN was measured directly and removed by ADR 0011:
the three BRIN indexes used `2,904 kB` per fact in child storage (see
`docs/perf/brin-comparison.json`), and no normal Q1-Q9 plan selected one.

## Python and integration tests

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07. Unit and
integration tests are selected by marker so CI never collects integration tests
without a database (or generated data).

```powershell
python -m pytest -m "not integration" -o addopts="" -q
```

Result: `64 passed, 18 deselected` (unit job; zero skipped).

```powershell
python -m pytest -m integration -o addopts="" -q
```

Result: `18 passed, 0 skipped, 64 deselected` against a live PostgreSQL and
Metabase. The CI integration job fails if any integration test is skipped.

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

## Currency cross-check

Dataset: 3,000 order lines / 12 months / seed 42 / end date 2026-12-07, and the
1,000,000-line performance dataset.

```powershell
docker exec dh-test-pg psql -U postgres -d dataharbor -P pager=off -c "select currency_code, count(*) as lines, count(distinct order_id) as orders, round(sum(net_amount),2) as local_amount, round(sum(amount_ars),2) as amount_ars, round(sum(amount_usd),2) as amount_usd, min(fx_rate_to_ars) as min_fx, max(fx_rate_to_ars) as max_fx from core.fact_sales group by currency_code order by currency_code; select round(sum(amount_ars),2) as total_ars, round(sum(amount_ars) filter (where currency_code='USD'),2) as usd_denominated_ars, round(100.0 * sum(amount_ars) filter (where currency_code='USD') / sum(amount_ars),4) as usd_share_pct from core.fact_sales;"
```

Standard dataset:

| Currency | Lines | Orders | Local amount | `amount_ars` | `amount_usd` | FX range |
|----------|------:|-------:|-------------:|-------------:|-------------:|---------:|
| ARS | 2,697 | 1,395 | 166,053,363.87 | 166,053,363.87 | 205,218.93 | 1.0 |
| USD | 303 | 165 | 11,771.10 | 9,467,711.06 | 11,771.10 | 746.69-862.48 |

- Total `amount_ars`: `175,521,074.93`.
- USD-denominated revenue converted to ARS: `9,467,711.06` (`5.3941%` of total).
- `amount_ars` includes USD-denominated orders: the USD share is `5.3941%` of the
  total.
- Recomputing each USD line as `net_amount * fx_rate_to_ars` gives `9,467,711.00`;
  the stored `amount_ars` is `9,467,711.06`, a `0.06` ARS line-rounding
  difference. The mart reconciliation uses `round(sum(amount_ars), 2)` and passes.
- The USD rates applied to the standard dataset are the 2026 monthly observations
  in `dbt/seeds/exchange_rates.csv`: `746.69` (2026-01) through `862.48`
  (2026-12).
- Total `amount_usd` is `216,990.03`; it is the USD-equivalent of **all** lines,
  not only USD-denominated orders.
- The old mixed-currency total `166,065,134.97` equals ARS local
  `166,053,363.87` plus USD local `11,771.10`; it is not a valid revenue total.
- USD-denominated ARS-converted revenue does not exceed the ARS total.

Performance dataset:

| Currency | Lines | Orders | Local amount | `amount_ars` | `amount_usd` | FX range |
|----------|------:|-------:|-------------:|-------------:|-------------:|---------:|
| ARS | 900,355 | 466,420 | 62,898,651,192.55 | 62,898,651,192.55 | 93,036,710.26 | 1.0 |
| USD | 99,645 | 51,854 | 6,600,004.05 | 4,534,060,964.42 | 6,600,004.05 | 517.58-862.48 |

- Total `amount_ars`: `67,432,712,156.97`.
- USD-denominated revenue converted to ARS: `4,534,060,964.42` (`6.7238%`).
- The exchange-rate seed contains USD-only monthly observations;
  `stg_seed__exchange_rates_daily` generates ARS `1.0` rows and forward-fills
  USD for every calendar day. Its full range is `2020-01-01` to `2029-12-31`,
  with USD rates from `60.000000` to `1196.430000`.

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

Results: ruff clean; mypy `Success: no issues found in 53 source files`;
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
