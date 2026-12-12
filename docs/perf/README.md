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

The final performance build passed `PASS=168 WARN=0 ERROR=0 SKIP=0 TOTAL=168`.
The fact tables held 1,000,000 sales lines, 621,042 payments and 21,600
inventory snapshots. The marts held 12,864 daily rows, 432 monthly rows and
28,800 product-margin rows.

## Indexes

Fact indexes are created by `dbt/macros/create_fact_tables.sql`:

- `fact_sales`: B-tree `date_sk`, `customer_sk`, `product_sk`,
  (`store_sk`, `order_date`), `order_id`.
- `fact_payments`: B-tree `date_sk`, `customer_sk`, `order_id`.
- `fact_inventory_snapshot`: B-tree `date_sk`,
  (`product_sk`, `store_sk`, `snapshot_date`).

There are no date-only fact indexes. Monthly partition pruning already selects
the relevant children, so a date-only index inside those children has no useful
selectivity. ADR 0011 records the direct BRIN-versus-B-tree measurement and the
decision to drop the original BRIN indexes.

Mart hot-path indexes are created through dbt `post_hook`:

- `mart_sales_daily` (`store_id`, `order_date`).
- `mart_sales_monthly` (`store_id`, `month_yyyymm`).
- `mart_product_margin` (`product_id`, `month_yyyymm`).

The mart hooks drop the schema-qualified index before creating it. dbt's table
materialization renames the previous table to a backup; an
`IF NOT EXISTS`-only hook would find the old index on the backup, skip creation,
and then lose the index when dbt drops the backup.

## Reproduction of the measurements

The exact nine queries are in `docs/perf/explain-queries.sql`. The benchmark
script reads that file, runs each query once to warm it, then records five warm
executions. Cold mode restarts the PostgreSQL container before each of three
measured executions. A container restart clears PostgreSQL shared buffers and
the process cache; it does **not** flush the host OS page cache.

```powershell
python docs/perf/benchmark.py --warm-runs 5 --cold-runs 3 --output docs/perf/benchmark-results.json
```

The JSON evidence contains every run, the median, the node types, and the exact
index names selected by the planner.

The earlier single-run plan captures are reproducible with:

```powershell
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\before-indexes.txt"
python -m dbt.cli.main run-operation create_fact_tables --profiles-dir .
docker exec dh-test-pg psql -U postgres -d dataharbor_perf -c "analyze core.fact_sales; analyze core.fact_payments; analyze core.fact_inventory_snapshot;"
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\after-indexes.txt"
python -m dbt.cli.main build --profiles-dir .
docker exec dh-test-pg psql -U postgres -d dataharbor_perf -c "analyze marts.mart_sales_daily; analyze marts.mart_sales_monthly; analyze marts.mart_product_margin;"
cmd /c "docker exec -i dh-test-pg psql -U postgres -d dataharbor_perf -P pager=off -v ON_ERROR_STOP=1 < docs\perf\explain-queries.sql > docs\perf\after-mart-indexes.txt"
```

## Queries

Each query below is executed once to warm it, then measured with five warm runs
and three cold runs; the Results table reports the medians. The benchmark wraps
every statement in `EXPLAIN (ANALYZE, BUFFERS)`.

```sql
-- Q1 fact_sales: one year, partition pruning + aggregate
SELECT
    date_trunc('month', order_date) AS month,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE order_date >= DATE '2026-01-01' AND order_date < DATE '2027-01-01'
GROUP BY 1
ORDER BY 1;

-- Q2 fact_sales: selective product_sk lookup
SELECT
    count(*) AS lines,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE product_sk = 202872479643300484;

-- Q3 fact_sales: order_id lookup
SELECT
    order_id,
    count(*) AS lines,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE order_id = 'ORD000000035'
GROUP BY order_id;

-- Q4 fact_sales: store + one month
SELECT
    order_date,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE
    store_sk = 578677625874587664
    AND order_date >= DATE '2026-11-01'
    AND order_date < DATE '2026-12-01'
GROUP BY order_date
ORDER BY order_date;

-- Q5 fact_payments: order_id lookup
SELECT
    count(*) AS payments,
    round(sum(amount_ars), 2) AS paid_ars
FROM core.fact_payments
WHERE order_id = 'ORD000000035';

-- Q6 fact_inventory_snapshot: product + store latest
SELECT
    snapshot_date,
    quantity_on_hand,
    inventory_value
FROM core.fact_inventory_snapshot
WHERE product_sk = 155716119501020455 AND store_sk = 416221417832341740
ORDER BY snapshot_date DESC
LIMIT 1;

-- Q7 mart_sales_daily: store + one month dashboard range
SELECT *
FROM marts.mart_sales_daily
WHERE store_id = 'ST001'
    AND order_date >= DATE '2026-11-01'
    AND order_date < DATE '2026-12-01'
ORDER BY order_date;

-- Q8 mart_sales_monthly: store + year dashboard filter
SELECT *
FROM marts.mart_sales_monthly
WHERE store_id = 'ST001' AND month_yyyymm >= '2026-01' AND month_yyyymm <= '2026-12'
ORDER BY month_sort;

-- Q9 mart_product_margin: product dashboard filter
SELECT *
FROM marts.mart_product_margin
WHERE product_id = 'PROD0470' AND month_yyyymm >= '2026-01'
ORDER BY month_yyyymm;
```

## Results

Each of Q1-Q9 uses five warm runs and three database-process-cold runs from
`benchmark-results.json`; the table reports the median. Times are milliseconds
from `Execution Time`.

| Query | Warm median | Cold median | Plan and index |
|-------|------------:|------------:|----------------|
| Q1 full-year sales aggregate | 134.340 | 182.512 | `Seq Scan` over 12 pruned partitions; no index |
| Q2 selective `product_sk` | 3.325 | 4.862 | bitmap index scan on per-partition `fact_sales_*_product_sk_idx` |
| Q3 `order_id` lookup | 3.364 | 4.289 | index scan on per-partition `fact_sales_*_order_id_idx` |
| Q4 store + month | 5.099 | 13.695 | bitmap index scan on `fact_sales_202611_store_sk_order_date_idx` |
| Q5 payments by `order_id` | 2.768 | 4.437 | index scan on per-partition `fact_payments_*_order_id_idx` |
| Q6 inventory product + store | 3.612 | 4.185 | index scan on `fact_inventory_snapshot_*_product_sk_store_sk_snapshot_idx` |
| Q7 daily dashboard range | 0.245 | 0.373 | bitmap index scan on `mart_sales_daily_store_order_date_idx`; sub-millisecond noise-level |
| Q8 monthly dashboard filter | 0.224 | 0.323 | bitmap index scan on `mart_sales_monthly_store_month_idx`; sub-millisecond noise-level |
| Q9 product margin filter | 0.143 | 0.144 | index scan on `mart_product_margin_product_month_idx`; sub-millisecond noise-level |

Interpretation:

- Q1 reads a full year and remains a sequential scan. Indexes do not help.
- Q2, Q3 and Q5 skip the partitions with no matching rows and use selective
  indexes; these are the largest reliable improvements.
- Q4 uses the composite `(store_sk, order_date)` index. Its cold/warm gap is
  larger than the other selective queries.
- Q6 was already fast; the product/store/date index keeps it in the low
  milliseconds but does not produce a dramatic gain.
- Q7-Q9 are index-backed. Their absolute values are below 1 ms, so treat
  ratios and sub-millisecond differences as noise-level rather than precise
  speedups.

Historical single-run values are kept for provenance only; they are not the
decision basis and should not be compared as if they were paired medians:

| Query | Before indexes | After fact indexes | After mart indexes |
|-------|---------------:|-------------------:|-------------------:|
| Q1 | 178.686 | 173.469 | 169.574 |
| Q2 | 145.968 | 4.879 | 5.477 |
| Q3 | 137.258 | 2.543 | 3.877 |
| Q4 | 10.197 | 5.310 | 6.526 |
| Q5 | 81.389 | 2.609 | 1.996 |
| Q6 | 4.038 | 3.819 | 5.430 |
| Q7 | 2.305 | 4.017 | 0.256 |
| Q8 | 0.569 | 0.379 | 0.097 |
| Q9 | 11.381 | 13.377 | 0.065 |

## BRIN measurement

The original BRIN indexes were compared with temporary date-only B-tree indexes
on `2026-01-01` to `2026-02-01`, with five warm runs, partition pruning off and
parallel query off. The artificial pruning-off setting isolates the index
behaviour that normal pruning hides. Reproduce with:

```powershell
python docs/perf/brin_comparison.py --runs 5 --output docs/perf/brin-comparison.json
```

| Fact | BRIN median | Date B-tree median | Normal target plan |
|------|------------:|-------------------:|--------------------|
| `fact_sales` | 18.033 ms | 17.457 ms | Q1 sequential scan; Q4 composite index |
| `fact_payments` | 69.351 ms | 9.537 ms | Q5 `order_id` index |
| `fact_inventory_snapshot` | 3.095 ms | 1.340 ms | Q6 product/store/date index |

Each BRIN parent is `0 bytes`; its 121 children total `2,904 kB` per fact, or
`8,712 kB` for all three. No normal Q1-Q9 plan selected a BRIN index. The
temporary B-tree indexes were dropped after the comparison, and the BRIN
indexes were dropped by ADR 0011.

## Raw evidence

- `before-indexes.txt` - historical single-run plans with no fact or mart
  indexes.
- `after-indexes.txt` - historical single-run plans with fact indexes only.
- `after-mart-indexes.txt` - historical single-run plans with fact and mart
  indexes.
- `benchmark-results.json` - final multi-run warm/cold evidence with plans and
  index names.
- `benchmark.py` - reproducible benchmark runner.
- `brin-comparison.json` - BRIN-versus-B-tree per-run medians and child sizes.
- `brin_comparison.py` - reproducible BRIN comparison runner.
- `explain-queries.sql` - the exact nine queries.

## Caveats

- Local Docker PostgreSQL 16, single client. No concurrent dashboard load, no
  multi-tenant contention, no network or BI rendering time.
- Cold means the PostgreSQL container was restarted before each measured run;
  the host OS page cache was not flushed.
- The dataset and index comparison are specific to this 1M-line generator and
  PostgreSQL planner. Re-run the benchmark after changing the generator,
  ingestion, models, partitioning or index set.
