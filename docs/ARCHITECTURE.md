# DataHarbor — Architecture

DataHarbor is a small, opinionated data platform for small and medium
businesses (SMEs). It is designed to be deployed by a freelancer for several
clients with minimal ceremony, while still being honest about the data: raw
inputs are immutable, every transformation is tested and every claim is backed
by a reproducible command.

## 1. Goals and non-goals

**Goals**

- Ingest messy SME data (CSV/XLSX, ERP database, REST API) with idempotent loads.
- Model it with a Kimball star schema and publish ready-made marts.
- Detect and record data-quality problems instead of silently "fixing" them.
- Ship Spanish dashboards with no custom frontend.
- Be reproducible: one command brings the whole demo up.

**Non-goals**

- Real-time streaming (batch only).
- A custom web UI.
- Integration with real third-party SaaS in the demo (the REST source is a
  bundled mock API; see `docs/adr/0004-mock-rest-source.md`).

## 2. Logical layers

```
                 +-----------+      +-----------+      +-----------+
   CSV / XLSX -->| ingestion |      | ingestion |<-----| ERP (SQL) |
                 +-----+-----+      +-----+-----+      +-----------+
                       |                  ^
                       v                  |
                 +-----+-----+      +-----+-----+
                 | raw.*     |<-----| mock API  |
                 | append-   |      +-----------+
                 | only      |
                 +-----+-----+
                       |
                 +-----v-----+   profile + contracts + rejected rows
                 | staging.* |   typing, normalization, dedup, CUIT/DNI
                 +-----+-----+
                       |
                 +-----v-----+   Kimball star schema, SCD2, inferred members
                 | core.*    |   partitioned facts, FX conversion
                 +-----+-----+
                       |
                 +-----v-----+   daily/monthly, margin, ABC, RFM, cohorts
                 | marts.*   |   tables + hot-path indexes
                 +-----+-----+
                       |
                 +-----v-----+
                 | Metabase  |   read-only role, Spanish dashboards
                 +-----------+

   Cross-cutting schemas:
     meta.*   pipeline_runs, rejected_rows, schema_drift, dq_results
     ops      roles, bootstrap scripts, init SQL
```

### Schemas

| Schema | Owner role | Purpose |
|--------|-----------|---------|
| `raw` | `dh_ingest` | Append-only landed data with technical columns. |
| `staging` | `dh_transform` | Typed/normalized/deduplicated views and tables. |
| `core` | `dh_transform` | Star schema: dimensions, facts, snapshots. |
| `marts` | `dh_transform` | Business-facing dbt tables with dashboard hot-path indexes. |
| `meta` | `dh_ingest`, `dh_transform` | Run metadata, rejected rows, DQ results. |
| `bi` | `dh_reader` | Read-only surface for Metabase (views on marts). |

## 3. Physical design

- PostgreSQL 16.
- Fact tables are **range-partitioned by month** on their event date. A
  partition per month keeps `VACUUM`, index maintenance and retention cheap.
- Monthly partition pruning handles date ranges, so there are no date-only
  fact indexes. **B-tree indexes** cover the measured selective fact paths:
  `product_sk`, `order_id`, store plus date, and the inventory
  product/store/date lookup. ADR 0011 records why the original BRIN proposals
  were dropped.
- Mart models are **dbt tables**, rebuilt by dbt; they are materialized in the
  dbt sense, not PostgreSQL `MATERIALIZED VIEW`s. The dashboard hot paths have
  post-hook indexes on `mart_sales_daily (store_id, order_date)`,
  `mart_sales_monthly (store_id, month_yyyymm)` and
  `mart_product_margin (product_id, month_yyyymm)`.
- Surrogate keys are integer sequence-backed identities; natural keys are kept
  for lineage and tests.

The 1M-line before/after `EXPLAIN (ANALYZE, BUFFERS)` evidence and reproduction
commands live in `docs/perf/README.md` and ADR 0010.

## 4. Ingestion design

Every extractor implements:

```python
class Extractor(Protocol):
    def extract(self, since: datetime | None) -> Iterable[Batch]: ...
```

- `FileDropExtractor` — CSV/XLSX, encoding detection, mixed date formats,
  decimal comma/point, header drift detection.
- `RelationalExtractor` — incremental by watermark column; periodic full-key
  reconciliation to detect hard deletes.
- `RestApiExtractor` — cursor pagination, rate limiting, retry with backoff.
  The demo targets the bundled mock API only.

Loads are idempotent: each row gets a deterministic `_row_hash` over its
business columns; `raw` tables carry a unique constraint on
`(_source, _batch_id, _row_hash)` so reloading the same batch is a no-op.
Rejected rows are written to `meta.rejected_rows` with a reason code.

## 5. Data contracts and profiling

Each source has a YAML contract validated by pydantic v2: expected columns,
types, nullability, regex patterns and tolerated null ratios. Pre-load
profiling records column type inference, null ratios, cardinality and value
patterns, compares against the previous run and writes schema drift to
`meta.schema_drift`. Contract severity decides whether drift fails or warns.

## 6. Orchestration

Dagster models the pipeline as software-defined assets (one asset per raw
table, staging model, core model and mart), with:

- schedules for daily ingestion + transform,
- a file sensor for the drop folder,
- monthly partitions to backfill historical periods,
- resources for PostgreSQL, the file system, SMTP and webhook alerts.

`meta.pipeline_runs` records run id, status, rows read/written/rejected and
duration per stage. Structured JSON logs go to stdout.

## 7. Data quality

- dbt tests: `unique`, `not_null`, `relationships`, `accepted_values`, plus
  dbt-utils and dbt-expectations.
- Singular SQL tests for cross-layer reconciliation.
- Python checks for volume anomalies (z-score over the last N runs), freshness
  and source-vs-warehouse totals.
- All results land in `meta.dq_results` and feed the Metabase DQ dashboard.

## 8. Security and multi-tenancy

- Secrets only from environment; `.env` is ignored.
- Least-privilege roles: `dh_ingest` (writer on raw/meta), `dh_transform`
  (writer on staging/core/marts/bi), `dh_reader` (read-only, used by BI).
- Multi-tenancy by **schema set per client** (see
  `docs/adr/0002-multi-tenancy.md`). The bootstrap script creates a schema set
  and roles for a new client; the default demo tenant is `demo`.

## 9. Design decisions

Each significant decision has an ADR in `docs/adr/`:

- `0001-postgres-schema-multi-tenancy` → see 0002.
- `0002-multi-tenancy.md` — schema-per-tenant.
- `0003-partitioning-and-indexes.md` — monthly range partitions, measured composite indexes.
- `0004-mock-rest-source.md` — bundled mock API, no real third-party claims.
- `0005-metabase-agpl.md` — AGPL implications of shipping Metabase.
- `0006-scd2-strategy.md` — SCD2 for customer and product history.
- `0007-protobuf-dagster-dbt.md` — protobuf pin shared by Dagster and dbt.

- `0008-currency-semantics.md` - ARS revenue, USD revenue and margin units.
- `0009-metabase-provisioning.md` - REST provisioning and tenant isolation.
- `0010-performance-indexes.md` - measured fact and mart indexes.
- `0011-drop-unused-brin-indexes.md` - BRIN removal after direct measurement.

## 10. What "done" means

See `AGENTS.md` §Definition of done. The only source of truth for metrics and
performance is `docs/PROJECT_FACTS.md`, populated from commands actually run
(locally or in CI), never from estimates.
