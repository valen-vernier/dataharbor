# BI and tenant provisioning

DataHarbor ships Spanish Metabase dashboards (Argentine business vocabulary)
and a schema-set-based tenant bootstrap. Both are idempotent: rerunning them
updates managed objects instead of creating duplicates.

## Metabase

`bi/` defines the warehouse connection, collection, 17 saved questions and 5
dashboards. Metabase OSS has no supported serialization API, so DataHarbor uses
the REST API through `bi.client.MetabaseClient`.

Required environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DH_METABASE_URL` | `http://localhost:3000` | Metabase base URL |
| `MB_ADMIN_EMAIL` | `admin@dataharbor.local` | Initial administrator |
| `MB_ADMIN_PASSWORD` | `DataHarbor123!` | Initial administrator password |
| `MB_SITE_NAME` | `DataHarbor` | Site name used during setup |
| `MB_SITE_LOCALE` | `es` | Site locale used during setup |
| `DH_READER_URL` | `postgresql://dh_reader:reader_pw@localhost:5432/dataharbor` | Read-only warehouse connection |
| `DH_METABASE_DB_HOST` | host from `DH_READER_URL` | Override when Metabase runs in Docker |
| `DH_METABASE_DB_PORT` | port from `DH_READER_URL` | Override when Metabase runs in Docker |

Run it after the dbt build:

```bash
python -m bi.provision --all
```

Inside Docker, Metabase reaches the host warehouse with
`DH_METABASE_DB_HOST=host.docker.internal` and the host-mapped PostgreSQL port.
In Compose, leave the defaults so it uses the `postgres` service.

Integration tests provision twice, assert the managed collection has no
duplicates, verify dashboard/card membership and execute every dashboard query
with the read-only role:

```bash
pytest -m integration tests/test_bi_provision.py
```

## Multi-tenant bootstrap

Create a schema set and isolated roles for a new client:

```bash
export DH_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/dataharbor
export DH_INGEST_PASSWORD=change-me
export DH_TRANSFORM_PASSWORD=change-me
export DH_READER_PASSWORD=change-me
python -m ops.scripts.bootstrap_tenant acme
```

The script creates `acme_raw`, `acme_staging`, `acme_core`, `acme_marts`,
`acme_meta`, `acme_bi` and the roles `acme_ingest`, `acme_transform`,
`acme_reader`. The reader gets `USAGE`/`SELECT` only on `core`, `marts`, `bi` and
`meta`, including future objects through default privileges. The script also
creates the observability and DQ tables in `acme_meta`.

Render the same dbt project into a tenant schema set:

```bash
cd dbt
dbt build --profiles-dir . --vars 'schema_prefix: acme_'
```

The dbt connection must use a role allowed to create in the tenant schemas (for
example `acme_transform`). Point the BI reader URL at `acme_reader` to keep the
tenant read-only. The bootstrap is idempotent and rotates the supplied role
passwords on each run.

Integration coverage creates two tenants, writes through the transform role,
verifies both reader roles, checks that the second reader cannot read the first
tenant and confirms the reader cannot create tables:

```bash
pytest -m integration tests/test_tenant_bootstrap.py
```
