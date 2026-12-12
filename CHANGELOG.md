# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-12

First public release of the turnkey mini data warehouse for SMEs.

### Added

- Idempotent ingestion for CSV/XLSX drop folders, a relational ERP database and
  a bundled mock REST API, with data contracts, profiling, rejected rows and
  schema-drift detection.
- dbt project with staging, a Kimball star schema (SCD2 dimensions, inferred
  members, monthly range-partitioned facts) and eight business marts: sales
  daily/monthly, currency exposure, product margin, product ABC, customer RFM,
  cohort retention and inventory.
- ARS/USD currency semantics with a daily FX seed and an explicit singular test.
- Python data-quality framework that reconciles marts against facts, checks
  freshness and detects volume anomalies, persisting results to `meta.dq_results`.
- Dagster orchestration: assets, a daily schedule, an incoming-file sensor,
  failure alerts and a monthly dbt backfill.
- Metabase provisioning with five Spanish dashboards and seventeen saved
  questions, using the supported `es` locale, plus a multi-tenant bootstrap for
  isolated schema sets.
- Performance work on a 1,000,000-line dataset: monthly partition pruning,
  measured hot-path B-tree indexes, and a reproducible `EXPLAIN` benchmark with
  warm and cold medians; unused BRIN proposals were measured and removed.
- Bilingual README, Spanish commercial document, Spanish demo script, CV entry,
  static landing page and this changelog.
- CI with six jobs (lint/types/unit, integration, sqlfluff + dbt parse, Docker
  build, Compose smoke, secret scan); the integration job fails on any skipped
  test and the Compose smoke gate fails on a non-zero pipeline exit.

### Verified at release

- `dbt build`: `PASS=168`.
- Unit tests: 61 passed. Integration tests: 18 passed, 0 skipped.
- Demo data quality: `13 pass, 1 warn, 0 fail` (seeded late-arriving customer).
- All six CI jobs green on the release commit.

See `docs/PROJECT_FACTS.md` for the exact commands behind these numbers.

[Unreleased]: https://github.com/valen-vernier/dataharbor/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/valen-vernier/dataharbor/releases/tag/v1.0.0
