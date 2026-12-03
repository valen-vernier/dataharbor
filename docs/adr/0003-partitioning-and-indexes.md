# ADR 0003 — Monthly partitions, BRIN on dates, composite FKs

- **Status**: accepted
- **Date**: 2026-01

## Context

Fact tables grow linearly with time (sales, payments, inventory snapshots).
Queries are overwhelmingly time-bounded ("this month", "last 12 months") and
join facts to dimensions by surrogate key. We need a physical design that stays
fast as history accumulates without hand-tuning every query.

## Decision

- **Range partition facts by month** on their event date (`order_date`,
  `payment_date`, `snapshot_date`). A `PARTITION BY RANGE` parent with monthly
  children keeps index maintenance, `VACUUM` and retention cheap.
- **BRIN indexes** on the monotonic date columns. BRIN is tiny and effective
  for append-only, time-ordered data; it avoids the write cost of a large
  B-tree on a column that is already clustered by ingestion order.
- **Composite B-tree indexes** on the fact-to-dimension foreign-key pairs that
  marts actually join on (e.g. `(product_sk, order_date)`).
- Heavy marts are **materialized views**, refreshed after `dbt build`.

Every index must be justified in this ADR and measured. Phase 7 records
`EXPLAIN (ANALYZE, BUFFERS)` before/after in `docs/PROJECT_FACTS.md`. Indexes
that do not show a benefit are removed; we do not keep decorative indexes.

## Consequences

- Ingestion must route rows to the right partition, so facts are materialized
  as partitioned tables with a default partition for safety.
- Partition management (create next month, detach old months) is a documented
  operational task.
- Past months are cheap to archive by detaching a partition.
