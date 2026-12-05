# ADR 0006 — SCD2 strategy: deterministic SQL plus snapshots

- Status: accepted
- Date: 2026-12-03

## Context

Customer and product attributes change over time and facts must join the
version that was valid on the event date. The same pipeline must be
reproducible from the raw layer, including on a clean database, and must also
support incremental CDC-style refreshes.

dbt snapshots alone are not enough for a clean rebuild: a snapshot needs a
prior snapshot state to compare against, so rebuilding from scratch yields a
single version. Pure snapshot-based SCD2 would make demos and tests depend on
run history.

## Decision

1. **Build SCD2 deterministically in SQL** (`dim_customer`, `dim_product`) from
   versioned staging. Each version carries `valid_from`; `lead()` computes the
   next version start and `valid_to` is the day before it. The result depends
   only on the raw data, so a full rebuild is reproducible.
2. **Keep dbt snapshots** (`snap_customers`, `snap_products`) as the CDC track
   for future incremental sources. They preserve history across runs even if a
   source stops emitting old versions.
3. Version the product catalog by unioning file and API sources ordered by
   `valid_from`; file rows win ties (`source_priority = 1`).

## Consequences

- A clean `dbt build` produces a correct SCD2 dimension without prior state.
- Facts join dimensions on `order_date between valid_from and valid_to`, so
  late-arriving facts get the historical version.
- Snapshot tables are auxiliary; the core dimensions remain the source of truth
  for BI.
- Singular tests assert no overlaps and exactly one current version per key.
