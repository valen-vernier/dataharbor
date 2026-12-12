# ADR 0010 - Phase 7 measured indexes and mart materialization

- **Status**: accepted; BRIN decision superseded by ADR 0011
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
- Add BRIN indexes on the fact event-date columns. **Superseded:** ADR 0011
  measured the BRIN indexes as unused by the benchmark workload and dropped
  them; no date-only B-tree replacement was kept.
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

Final medians from `docs/perf/benchmark-results.json`: five warm runs and three
PostgreSQL-container-restart cold runs. Cold mode does not flush the host OS
page cache. Historical single-run before/after values are in
`docs/perf/README.md` for provenance only.

| Query | Warm median | Cold median | Index |
|-------|------------:|------------:|-------|
| Q1 full-year sales aggregate | 134.340 ms | 182.512 ms | none; 12 pruned partitions |
| Q2 selective `product_sk` | 3.325 ms | 4.862 ms | `fact_sales_*_product_sk_idx` |
| Q3 `order_id` lookup | 3.364 ms | 4.289 ms | `fact_sales_*_order_id_idx` |
| Q4 store + month | 5.099 ms | 13.695 ms | `fact_sales_202611_store_sk_order_date_idx` |
| Q5 payments by `order_id` | 2.768 ms | 4.437 ms | `fact_payments_*_order_id_idx` |
| Q6 inventory product + store | 3.612 ms | 4.185 ms | `fact_inventory_snapshot_*_product_sk_store_sk_snapshot_idx` |
| Q7 daily dashboard range | 0.245 ms | 0.373 ms | `mart_sales_daily_store_order_date_idx`; sub-ms noise-level |
| Q8 monthly dashboard filter | 0.224 ms | 0.323 ms | `mart_sales_monthly_store_month_idx`; sub-ms noise-level |
| Q9 product margin filter | 0.143 ms | 0.144 ms | `mart_product_margin_product_month_idx`; sub-ms noise-level |

Q1 is I/O-bound and remains a sequential scan. Q7-Q9 are below 1 ms, so their
absolute values and ratios are noise-level. The final post-build plan capture
in `docs/perf/after-mart-indexes.txt` shows the same index plans.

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
