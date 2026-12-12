# AGENTS.md — DataHarbor engineering guide

This file is the contract for humans and AI agents working on DataHarbor.
Read it before changing anything. When in doubt, prefer the smallest change that
keeps `docker compose up --build` and the CI pipeline green.

## What DataHarbor is

A turnkey mini data warehouse for SMEs. It ingests messy CSV/XLSX, a relational
ERP database and a REST API into PostgreSQL 16, models them through
`raw -> staging -> core (star schema) -> marts`, enforces data quality and serves
Spanish dashboards from Metabase. Orchestration is Dagster.

## Language policy

- **Product UI, dashboards, end-user docs**: Spanish content with Argentine
  business vocabulary. Metabase's supported site locale is `es`; do not claim
  the unsupported `es-AR` Metabase locale.
- **Code, comments, commit messages, developer docs, README body**: English,
  except the Spanish README section which comes first.
- Never mix languages inside a single file unless it is explicitly bilingual.

## Golden rules (anti-hallucination)

1. **No invented numbers.** Every metric in docs, CV text, README or release
   notes must come from a command that was actually run or from a CI artifact.
   Otherwise write `unverified` and explain why.
2. **Never weaken a test, assertion or threshold to make CI pass.** Fix the
   root cause in a small atomic commit or report the failure honestly.
3. **Secrets never enter the repo or logs.** Everything comes from the
   environment; `.env` is git-ignored, `.env.example` documents the keys.
4. **Raw layer is append-only and immutable.** Re-ingesting the same batch must
   not create duplicates.
5. **Evidence over claims.** Performance and quality claims belong in
   `docs/PROJECT_FACTS.md` with the exact command used to produce them.

## Repository layout

```
/ingestion      Python extractors, contracts, profiling, loaders, tests
/orchestration  Dagster definitions (assets, schedules, sensors, resources)
/dbt            dbt project: staging, core, marts, snapshots, seeds, macros, tests
/generator      Synthetic data generator (Faker es_AR) + defect manifest
/bi             Metabase provisioning, dashboard definitions (Spanish)
/ops            Docker files, init SQL, role/bootstrap scripts
/docs           Architecture, data model, DQ, security, commercial, ADRs, samples
/landing        Static landing page (GitHub Pages)
```

## Toolchain and versions

- Python **3.12** in containers and CI. The local dev interpreter may differ;
  do not rely on interpreter-specific behaviour.
- PostgreSQL **16**.
- dbt-core + dbt-postgres, sqlfluff, Dagster, Metabase OSS, Polars, openpyxl,
  httpx + tenacity, pydantic v2, psycopg 3.
- Ruff (lint + format), mypy, pytest + pytest-cov, testcontainers-python,
  pre-commit, GitHub Actions, Makefile, Faker (es_AR).

## Common commands

```bash
make up            # docker compose up --build (postgres, dagster, metabase, demo)
make down          # docker compose down -v
make generate      # build the synthetic dataset + defect manifest
make ingest        # run ingestion against the demo sources
make dbt           # dbt deps + dbt build
make pipeline      # generate -> ingest -> dbt build -> dq
make test          # pytest (unit)
make lint          # ruff + mypy + sqlfluff
make smoke         # end-to-end smoke summary
```

Container-first: if Docker is available, run inside Compose. Locally you can
still run pure-Python unit tests with `pytest ingestion generator`.

## Conventions

- **Commits**: Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`,
  `test:`, `refactor:`, `ci:`). Small and atomic.
- **Python**: type hints on all public functions, docstrings on public
  functions/classes, `ruff` + `mypy` clean. No secrets in code. Prefer stdlib.
- **SQL**: `sqlfluff` clean (postgres dialect), lowercase keywords, explicit
  column lists in models, CTEs over nested subqueries.
- **dbt**: one model per file, `ref()`/`source()` only, tests next to the
  model in YAML, snapshots for SCD2, seeds for reference data (holidays, FX).
- **Naming**: `stg_<source>__<entity>`, `dim_<entity>`, `fact_<entity>`,
  `mart_<topic>`. Surrogate keys are `<entity>_sk`.
- **Idempotency**: every loader uses `_row_hash` + a unique constraint or an
  upsert; every dbt model is deterministic.
- **Tests**: every bug fix ships with a regression test. Tests never hit the
  network; REST is mocked locally.

## Phase plan

| Phase | Scope | Status |
|-------|-------|--------|
| 0 | AGENTS, ARCHITECTURE, DATA_MODEL | done |
| 1 | Foundations: monorepo, Compose, schemas/roles, config, CI skeleton, generator v1 + defect manifest | done |
| 2 | Ingestion: extractors, contracts, profiling, idempotent raw loads, rejected rows, tests | done |
| 3 | dbt staging + core star schema (SCD2, inferred members, partitioned facts) | done |
| 4 | Marts + DQ framework (dbt tests, reconciliation, anomaly detection) + golden tests | done |
| 5 | Dagster orchestration, schedules, sensors, backfills, observability, alerts | done |
| 6 | Metabase provisioning + Spanish dashboards + multi-tenant bootstrap | done |
| 7 | Performance: partitioning, measured indexes, materialization, EXPLAIN before/after | done |
| 8 | Verification: CI + smoke green, assertion audit, PROJECT_FACTS | pending |
| 9 | Packaging: README ES/EN, demo, commercial docs, CV entry, landing, release | pending |

Status values are updated at the end of each phase in the same commit that
closes the phase.

## Definition of done

- `docker compose up --build` works from a clean clone and runs the demo
  end to end with populated dashboards.
- All CI jobs are green on HEAD with no relaxed assertions.
- Idempotency, SCD2, golden and defect-manifest tests pass.
- README explains what it is, why it matters, how to run it, how layers and
  quality checks work, and how to add a source connector in under 30 lines.
