# ADR 0003 — Monthly partitions, BRIN on dates, composite FKs

- **Status**: accepted; exact measured index set updated by ADR 0010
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
- **Composite B-tree indexes** on the fact paths that marts actually filter or
  join on (for example `(store_sk, order_date)`).
- Heavy marts are **dbt tables**, rebuilt by dbt. They are materialized in the
  dbt sense, not PostgreSQL `MATERIALIZED VIEW`s. Dashboard hot paths receive
  targeted post-hook indexes.

Every index must be justified in this ADR and measured. Phase 7 records
`EXPLAIN (ANALYZE, BUFFERS)` before/after in `docs/PROJECT_FACTS.md`. Indexes
that do not show a benefit are removed; we do not keep decorative indexes.
The final index set and measured results are in ADR 0010 and
`docs/perf/README.md`.

## Consequences

- Ingestion must route rows to the right partition, so facts are materialized
  as partitioned tables with a default partition for safety.
- Partition management (create next month, detach old months) is a documented
  operational task.
- Past months are cheap to archive by detaching a partition.
