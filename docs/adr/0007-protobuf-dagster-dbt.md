# ADR 0007 — Pin protobuf for Dagster and dbt coexistence

- **Status**: accepted
- **Date**: 2026-12-07

## Context

The orchestration extra installs Dagster alongside the dbt development
dependencies in the same Python environment. Dagster's dependency range accepts
protobuf 4 through 7, while dbt-core requires protobuf `<6`. Without an explicit
constraint, a fresh resolver run can select protobuf 6 and leave `pip check`
reporting an incompatible dbt environment even though both packages were
installed.

The local environment is not allowed to mask this: containers and CI install the
same extras from `pyproject.toml`.

## Decision

Pin `protobuf>=5,<6` in the `orchestration` extra. This satisfies dbt-core and
stays inside Dagster's supported range. The orchestration validation commands
(`dagster definitions validate`, dbt build, and `pip check`) must run after any
dependency change.

## Consequences

- A clean `pip install -e ".[dev,orchestration]"` resolves one compatible
  protobuf version.
- Dagster and dbt can share the environment used by tests and the demo image.
- Upgrading Dagster or dbt requires revisiting this pin when their protobuf
  ranges change.
