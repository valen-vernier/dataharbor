# ADR 0001 — Record architecture decisions

- **Status**: accepted
- **Date**: 2026-01

## Context

DataHarbor makes several opinionated choices (PostgreSQL, dbt, Dagster,
Metabase, multi-tenancy, partitioning). Without a record, future maintainers
cannot tell a deliberate decision from an accident, and reviewers cannot audit
trade-offs.

## Decision

Every significant, hard-to-reverse decision is recorded as a numbered ADR in
`docs/adr/`. ADRs are short: context, decision, consequences. They are never
edited retroactively; a later ADR supersedes an earlier one and says so.

## Consequences

- Slight documentation overhead per decision.
- A clear audit trail for the "why", which matters for a product a freelancer
  hands over to a client.
