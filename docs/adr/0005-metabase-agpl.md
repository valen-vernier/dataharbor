# ADR 0005 — Metabase OSS and AGPL implications

- **Status**: accepted
- **Date**: 2026-01

## Context

DataHarbor uses Metabase as its BI layer because it is mature, self-hosted and
Spanish-friendly. Metabase OSS is distributed under the **AGPLv3**. That
license has real obligations for anyone who modifies Metabase and offers it as
a network service.

## Decision

Use **Metabase OSS unmodified** as a separate service, deployed alongside
DataHarbor and provisioned through its HTTP API (dashboards as code). We do not
link Metabase into our own code and we do not distribute a modified Metabase.

Because the legal analysis depends on how a given client deploys and whether
they modify Metabase, `docs/COMMERCIAL.md` explains the AGPL implications for
freelancers and clients and recommends getting legal advice for commercial
redistribution or SaaS scenarios. This document is not legal advice.

## Consequences

- Safe default: run stock Metabase, keep our code in separate processes.
- If a client needs to modify Metabase and expose it over the network, they
  must review AGPL obligations (source availability) with counsel.
- An alternative BI can be swapped in later without touching the warehouse
  layers, because the BI surface is a read-only role over `marts`/`bi`.
