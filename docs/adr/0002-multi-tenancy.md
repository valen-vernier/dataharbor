# ADR 0002 — Multi-tenancy by schema set per client

- **Status**: accepted
- **Date**: 2026-01

## Context

The product is deployed by a freelancer for multiple small clients. Options:

1. **Database per client** — strongest isolation, but heavier operations
   (connections, migrations, backups per DB) and awkward for a single Compose
   stack.
2. **Schema set per client** in one database — good isolation at the object
   level, cheap operations, one connection pool, easy cross-tenant tooling.
3. **Row-level tenant column** — cheapest storage, but every model and role
   must remember the filter; high risk of cross-tenant leaks in a small team.

## Decision

Use a **schema set per client** in a single PostgreSQL database. The demo
tenant uses the unprefixed names (`raw`, `staging`, `core`, `marts`, `meta`,
`bi`). Additional tenants use a prefix (`<tenant>_raw`, `<tenant>_core`, ...)
created by `ops/scripts/bootstrap_tenant.py`. Each tenant gets its own role
credentials in the deployment environment. BI connects with a read-only role
that is granted `USAGE`/`SELECT` only on that tenant's schemas.

The unprefixed demo names are a convenience for the reference deployment; the
bootstrap script is the supported path for a real client.

## Consequences

- One database to back up, migrate and monitor.
- No risky "WHERE tenant_id = ?" to forget.
- Cross-tenant analytics are possible but must be explicitly granted to a
  dedicated role; the default reader cannot cross tenants.
- dbt targets a single schema set per run; rendering a tenant requires
  `--vars 'schema_prefix: <tenant>_'` so models, seeds and sources resolve to the
  prefixed schemas.
