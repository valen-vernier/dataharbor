# ADR 0009 - Provision Metabase with the REST API, not serialization

- **Status**: accepted
- **Date**: 2026-12-08

## Context

DataHarbor must create a warehouse connection, a collection, 17 saved questions,
and 5 Spanish dashboards in Metabase. Two mechanisms are commonly suggested:
Metabase serialization (export/import YAML) and the REST API.

Metabase's supported UI locale is `es`, not the regional `es-AR` code. The
dashboards use Argentine business vocabulary in their content, but the site
locale must be one Metabase recognizes. Verified against the running OSS
instance (`metabase/metabase:v0.65.8.2`): `GET /api/session/properties`
returns 36 `available-locales` including `es` (Spanish) but no `es-AR`.

Metabase serialization is an enterprise/paid feature in the OSS distribution
used by this project. Relying on it would make a documented feature fail on the
default self-hosted image.

## Decision

Use the REST API through `bi.client.MetabaseClient` and `bi.provision`. The
provisioner reconciles managed objects by name inside the DataHarbor collection
so a second run updates existing cards and dashboards instead of duplicating
them. It uses the read-only warehouse role for the Metabase database connection.

Tenant isolation is separate: `ops.scripts.bootstrap_tenant` creates a schema
set plus ingest/transform/reader roles per tenant, as described in ADR 0002.

## Consequences

- Provisioning works with the OSS Metabase image used by Docker Compose and CI.
- `MB_SITE_LOCALE` is set to `es`. Documentation says "Spanish" rather than
  claiming an unsupported `es-AR` Metabase locale.
- Idempotency is tested by provisioning twice and checking the managed card and
  dashboard names and IDs.
- Dashboard SQL executes through `dh_reader`, and the integration test verifies
  that role cannot create tables.
- A future move to Metabase Enterprise could replace this layer, but it is not a
  dependency of the current product.
