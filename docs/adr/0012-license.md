# ADR 0012 — License

- **Status**: accepted
- **Date**: 2026-12

## Context

DataHarbor is a portfolio and delivery project that a freelancer deploys for
different SME clients. The repository mixes our own Python, SQL and dbt code
with third-party services: PostgreSQL, dbt, Dagster and Metabase. The project
needs a permissive license that lets a client or another developer run, modify
and redistribute the DataHarbor code with minimal friction.

## Decision

License the DataHarbor source code under the **MIT** license (`LICENSE`). The
license applies to our code only. Third-party components keep their own
licenses: Metabase OSS is AGPLv3 (see ADR 0005), and Python, dbt, Dagster and
PostgreSQL keep their upstream terms.

## Consequences

- Anyone can use, modify and redistribute the DataHarbor code, including in a
  commercial engagement, provided the copyright notice is kept.
- The MIT grant does not relicense Metabase or any other dependency; clients
  deploying a modified Metabase must review AGPL obligations with counsel.
- `pyproject.toml` declares `license = { text = "MIT" }`, consistent with this
  decision.
