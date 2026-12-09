# ADR 0010 - Phase 7 measured indexes and mart materialization

- **Status**: accepted
- **Date**: 2026-12-08

## Context

At the start of Phase 7, `pg_indexes` returned zero rows for `core`,
`marts` and `staging`, despite the architecture document describing BRIN and
composite indexes. The marts were already physical tables, not PostgreSQL
`MATERIALIZED VIEW`s.

The benchmark workload is a deterministic 1,000,000-line, 36-month dataset
(seed 42, 2024-01-01 to 2026-12-07) loaded through the real ingestion pipeline
and built with dbt. The nine benchmark queries are in
`docs/perf/explain-queries.sql`; raw `EXPLAIN (ANALYZE, BUFFERS)` output is in
`docs/perf/`.

## Decision

- Keep monthly range partitioning for the three fact tables.
- Add BRIN indexes on the fact event-date columns.
- Add B-tree indexes on the measured selective fact paths:
  - `fact_sales`: `date_sk`, `customer_sk`, `product_sk`,
    `(store_sk, order_date)`, `order_id`.
  - `fact_payments`: `date_sk`, `customer_sk`, `order_id`.
  - `fact_inventory_snapshot`: `date_sk`,
    `(product_sk, store_sk, snapshot_date)`.
- Keep marts as dbt tables. They are already materialized by dbt and rebuild
  quickly; adding PostgreSQL materialized views would duplicate storage and
  add refresh complexity without a measured benefit.
- Add dashboard hot-path indexes through dbt post-hooks:
  - `mart_sales_daily (store_id, order_date)`.
  - `mart_sales_monthly (store_id, month_yyyymm)`.
  - `mart_product_margin (product_id, month_yyyymm)`.
- Do not add indexes to the small RFM and inventory marts; they were not on the
  measured dashboard hot path.

## Evidence

Execution times from a single warm-cache run. Q1-Q6 compare no indexes with the
fact indexes. Q7-Q9 compare no indexes with the mart indexes. Values below
roughly 2 ms and Q1 are treated as noise or I/O-bound.

| Query | Before | After | Result |
|-------|-------:|------:|--------|
| Q1 full-year sales aggregate | 178.686 ms | 173.469 ms | unchanged |
| Q2 selective `product_sk` | 145.968 ms | 4.879 ms | ~30x faster |
| Q3 `order_id` lookup | 137.258 ms | 2.543 ms | ~54x faster |
| Q4 store + month | 10.197 ms | 5.310 ms | ~2x faster |
| Q5 payments by `order_id` | 81.389 ms | 2.609 ms | ~31x faster |
| Q6 inventory product + store | 4.038 ms | 3.819 ms | no material change |
| Q7 daily dashboard range | 2.305 ms | 0.256 ms | ~9x faster |
| Q8 monthly dashboard filter | 0.569 ms | 0.097 ms | ~6x faster |
| Q9 product margin filter | 11.381 ms | 0.065 ms | ~175x faster |

The final post-build run is in `docs/perf/after-mart-indexes.txt`; it confirmed
the same index plans (bitmap scans for daily and monthly marts, index scan for
product margin).

Fact index storage on the performance database:

| Fact | Table | Indexes | Total |
|------|------:|--------:|------:|
| `fact_sales` | 183 MB | 65 MB | 248 MB |
| `fact_payments` | 91 MB | 39 MB | 130 MB |
| `fact_inventory_snapshot` | 2.2 MB | 9.0 MB | 11 MB |

Mart index storage is about 1.6 MB across the three indexes.

## Consequences

- The full-year aggregate remains a sequential scan of the relevant
  partitions; indexes do not help an aggregate that reads most of the year.
- The selective lookups and dashboard filters are now index-backed.
- Partitioned parents propagate index creation to all monthly children.
- dbt's table materialization renames the previous table to a backup before
  running post-hooks. The mart hooks drop the old schema-qualified index before
  creating the new one; `CREATE INDEX IF NOT EXISTS` alone would leave the
  index attached to the backup table and lose it on cleanup.
- The benchmark is a single local run, not a load test. It does not prove
  concurrency or multi-tenant performance.
