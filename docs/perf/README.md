# Phase 7 performance evidence

This directory contains the reproducible performance check requested in
Phase 7. It uses a deterministic 1,000,000-order-line dataset, the real
ingestion pipeline, dbt, and `EXPLAIN (ANALYZE, BUFFERS)`.

## Dataset

Generated with the standard generator:

```powershell
python -m generator --order-lines 1000000 --months 36 --end-date 2026-12-07 --out-dir data/perf
```

| Item | Value |
|------|------:|
| Order lines | 1,000,000 |
| Months | 36 |
| Start / end | 2024-01-01 / 2026-12-07 |
| Seed | 42 |
| Orders | 518,274 |
| Payments | 621,042 |
| Order files | 36 |
| Customer rows / distinct | 5,952 / 5,050 |
| Product rows / distinct | 1,166 / 800 |
| Stores | 12 |
| Inventory rows | 21,600 |

Seeded defects:

| Defect | Count |
|--------|------:|
| Duplicate customer spelling | 50 |
| Mixed date formats | 259,059 |
| Decimal comma | 243,111 |
| Product category change | 248 |
| Missing customer order | 6,719 |
| Duplicate file | 1 |
| Invalid CUIT | 50 |
| Negative quantity | 5,941 |
| Price outlier | 7,696 |

## Environment

```powershell
$env:POSTGRES_HOST="localhost"
$env:POSTGRES_PORT="55432"
$env:POSTGRES_DB="dataharbor_perf"
$env:POSTGRES_USER="postgres"
$env:POSTGRES_PASSWORD="postgres"
$env:DH_DBT_USER="dh_transform"
$env:DH_DBT_PASSWORD="transform_pw"

$env:DH_ADMIN_URL="postgresql://postgres:postgres@localhost:55432/dataharbor_perf"
$env:DH_INGEST_URL="postgresql://dh_ingest:ingest_pw@localhost:55432/dataharbor_perf"
$env:DH_TRANSFORM_URL="postgresql://dh_transform:transform_pw@localhost:55432/dataharbor_perf"
$env:DH_READER_URL="postgresql://dh_reader:reader_pw@localhost:55432/dataharbor_perf"
$env:DH_API_BASE_URL="http://localhost:8098"
$env:DH_API_TOKEN="demo-token"
```

The performance database and roles were created once:

```powershell
docker exec dh-test-pg createdb -U postgres dataharbor_perf
docker exec -e POSTGRES_DB=dataharbor_perf dh-test-pg bash /docker-entrypoint-initdb.d/01_roles.sh
docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf < ops/db/init/02_meta.sql
```

The performance mock API was started on port 8098:

```powershell
python -m ops.mockapi.server --data data/perf/api/product_catalog.json --port 8098
```

## Load and build

```powershell
python -m generator.load_erp --erp-dir data/perf/erp --database-url postgresql://postgres:postgres@localhost:55432/dataharbor_perf
python -m ingestion --all --incoming-dir data/perf/incoming
```

The ingestion summary on the 1M dataset was:

```text
ok: true
files batches: 40
rows_read: 1,655,937
rows_written: 1,628,160
duplicates_skipped: 27,777
erp stores: 12; inventory: 21,600
api rows_read/written: 1,166
```

Then:

```powershell
python -m dbt.cli.main deps --profiles-dir .
python -m dbt.cli.main run-operation create_fact_tables --profiles-dir .
python -m dbt.cli.main build --profiles-dir .
```

The final performance build passed `PASS=167 WARN=0 ERROR=0 SKIP=0 TOTAL=167`.
The fact tables held 1,000,000 sales lines, 621,042 payments and 21,600
inventory snapshots. The marts held 12,864 daily rows, 432 monthly rows and
28,800 product-margin rows.

## Indexes

Fact indexes are created by `dbt/macros/create_fact_tables.sql`:

- `fact_sales`: BRIN(`order_date`); B-tree `date_sk`, `customer_sk`,
  `product_sk`, (`store_sk`, `order_date`), `order_id`.
- `fact_payments`: BRIN(`payment_date`); B-tree `date_sk`, `customer_sk`,
  `order_id`.
- `fact_inventory_snapshot`: BRIN(`snapshot_date`); B-tree `date_sk`,
  (`product_sk`, `store_sk`, `snapshot_date`).

Mart hot-path indexes are created through dbt `post_hook`:

- `mart_sales_daily` (`store_id`, `order_date`).
- `mart_sales_monthly` (`store_id`, `month_yyyymm`).
- `mart_product_margin` (`product_id`, `month_yyyymm`).

The mart hooks drop the schema-qualified index before creating it. dbt's table
materialization renames the previous table to a backup; an
`IF NOT EXISTS`-only hook would find the old index on the backup, skip creation,
and then lose the index when dbt drops the backup.

## Reproduction of the measurements

```powershell
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\before-indexes.txt"
```

Create the fact indexes, run `ANALYZE`, and repeat:

```powershell
python -m dbt.cli.main run-operation create_fact_tables --profiles-dir .
docker exec dh-test-pg psql -U postgres -d dataharbor_perf -c "analyze core.fact_sales; analyze core.fact_payments; analyze core.fact_inventory_snapshot;"
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\after-indexes.txt"
```

Build the marts with the post-hook indexes, run `ANALYZE`, and repeat again:

```powershell
python -m dbt.cli.main build --profiles-dir .
docker exec dh-test-pg psql -U postgres -d dataharbor_perf -c "analyze marts.mart_sales_daily; analyze marts.mart_sales_monthly; analyze marts.mart_product_margin;"
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\after-mart-indexes.txt"
```

## Results

Times are milliseconds from `Execution Time` in the raw plans. This is one
warm-cache run, not a load test.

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

Interpretation:

- Q1 reads most of a year and remains a sequential scan; indexes do not help.
- Q2, Q3 and Q5 switch from scanning all 121 partitions to index/bitmap scans;
  the gains are roughly 27x to 54x.
- Q4 uses `(store_sk, order_date)`; the gain is around 2x and the run-to-run
  variance is noticeable.
- Q6 was already fast; the index does not materially improve it.
- Q7-Q9 become index-backed dashboard queries. Q9 drops from about 11 ms to
  below 0.1 ms.
- Q7's 4.017 ms "after fact" value is noise from an unindexed mart scan; the
  final indexed run is 0.256 ms.

## Raw evidence

- `before-indexes.txt` - no fact or mart indexes.
- `after-indexes.txt` - fact indexes only.
- `after-mart-indexes.txt` - fact and mart indexes, captured after the final
  full dbt build.
- `explain-queries.sql` - the exact nine queries.

## Caveats

- Local Docker PostgreSQL 16, single client, warm cache.
- No concurrent dashboard load, no multi-tenant contention, no network or BI
  rendering time.
- Results are specific to this 1M-line dataset and PostgreSQL planner. Re-run
  the commands after changing the generator, ingestion, models or index set.
