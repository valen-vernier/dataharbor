# ADR 0011 - Drop unused BRIN indexes on fact event dates

- **Status**: accepted
- **Date**: 2026-12-08
- **Supersedes**: the BRIN part of ADR 0003 and ADR 0010

## Context

ADR 0003 and ADR 0010 added BRIN indexes on `order_date`, `payment_date` and
`snapshot_date` on the assumption that they would help time-bounded fact
queries. The Phase 7 benchmark uses monthly range partitions, so a normal date
filter prunes to the relevant monthly children before the index can help. The
remaining date predicate matches every row in the selected child; a date-only
index inside that child has no useful selectivity.

The final Q1-Q9 plans confirm this:

- Q1 (full-year sales aggregate) uses a parallel sequential scan.
- Q2 and Q3 use the `product_sk` and `order_id` B-tree indexes.
- Q4 uses the `(store_sk, order_date)` composite B-tree.
- Q5 uses the payments `order_id` B-tree.
- Q6 uses the inventory `(product_sk, store_sk, snapshot_date)` B-tree.
- Q7-Q9 use the mart dashboard indexes.
- No normal benchmark query selects a BRIN index.

## Measurement

To avoid relying only on plan inspection, the three date indexes were compared
directly on the 1M-line performance database. The test used a one-month window
(`2026-01-01` to `2026-02-01`), five warm runs per index type,
`max_parallel_workers_per_gather=0`, and `enable_partition_pruning=off`.
Turning pruning off forces the planner to consider every child and is
deliberately artificial; it isolates the index behaviour that normal pruning
hides. Reproduce with:

```powershell
python docs/perf/brin_comparison.py --runs 5 --output docs/perf/brin-comparison.json
```

| Fact | BRIN median | Date B-tree median | Normal-pruned target plan |
|------|------------:|-------------------:|---------------------------|
| `fact_sales` | 18.033 ms | 17.457 ms | Q1: parallel sequential scan; Q4: composite index |
| `fact_payments` | 69.351 ms | 9.537 ms | Q5: `order_id` B-tree |
| `fact_inventory_snapshot` | 3.095 ms | 1.340 ms | Q6: product/store/date B-tree |

The B-tree is faster in the artificial pruning-off case, but a date-only
B-tree is still redundant after normal partition pruning. It would add 121
child indexes per fact and write cost during ingestion without changing any
normal benchmark plan. Raw per-run medians are in
`docs/perf/brin-comparison.json`.

BRIN storage was small but real: each parent BRIN index is `0 bytes`, while its
121 children total `2,904 kB` per fact (`8,712 kB` for all three).

## Decision

- Drop `fact_sales_order_date_brin`, `fact_payments_payment_date_brin` and
  `fact_inventory_snapshot_date_brin`.
- Do not replace them with date-only B-tree indexes.
- Keep the measured selective and composite B-tree indexes from ADR 0010.
- Keep monthly range partitioning. It is the mechanism that makes date-only
  indexes unnecessary.

## Consequences

- New databases created by `create_fact_tables` have no BRIN indexes.
- Existing databases must drop the three BRIN indexes once; the macro no longer
  recreates them.
- The dashboard and lookup indexes remain unchanged. Re-run the benchmark after
  changing partitioning or the query workload; a date-only index may become
  useful only if partition pruning stops applying to a real query.
- ADR 0010 remains the record of the retained B-tree and mart indexes, but its
  BRIN decision is superseded by this ADR.
