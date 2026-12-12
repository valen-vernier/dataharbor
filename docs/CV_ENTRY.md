# CV entry — DataHarbor (English)

**DataHarbor — turnkey mini data warehouse for SMEs** (personal portfolio
project)

Designed and built an end-to-end analytics platform that turns messy SME data
into tested, dashboard-ready marts.

- Built idempotent ingestion for CSV/XLSX drop folders, a relational ERP
  database and a REST API, with data contracts, profiling, rejected-row tracking
  and schema-drift detection.
- Modeled the warehouse in dbt as a Kimball star schema: SCD2 dimensions,
  inferred members, ARS/USD FX conversion and facts range-partitioned by month.
- Delivered eight business marts (sales daily/monthly, currency exposure,
  product margin, ABC, customer RFM, cohort retention, inventory) and five
  Spanish Metabase dashboards with 17 saved questions, provisioned as code.
- Implemented a Python data-quality framework that reconciles every mart against
  the facts, checks freshness and detects volume anomalies; results are persisted
  and surfaced in a dashboard.
- Orchestrated the pipeline with Dagster (assets, daily schedule, file sensor,
  failure alerts, monthly backfill) and added a multi-tenant schema bootstrap
  with least-privilege roles.
- Measured performance on a 1,000,000-line dataset with reproducible
  `EXPLAIN (ANALYZE, BUFFERS)` benchmarks (warm and cold medians); kept the
  indexes that the plans actually used and removed measured-unused BRIN indexes.
- Set up a six-job GitHub Actions pipeline (lint/types/unit, integration,
  SQLFluff + dbt parse, Docker build, Compose smoke, secret scan) and enforced
  zero skipped integration tests.
- Verified at release: `dbt build` `PASS=168`, 61 unit tests, 18 integration tests
  with 0 skipped, and demo data quality `13 pass, 1 warn, 0 fail`.

**Stack:** Python 3.12, PostgreSQL 16, dbt, Dagster, Metabase, Polars, Pydantic,
psycopg 3, Docker Compose, Ruff, mypy, pytest, GitHub Actions.
