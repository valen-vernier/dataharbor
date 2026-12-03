# ADR 0004 — Bundle a mock REST API, never claim third-party integration

- **Status**: accepted
- **Date**: 2026-01

## Context

The product needs a REST extractor that demonstrates pagination, rate limits
and retry with backoff. Integrating a real third-party platform in a portfolio
project is dishonest if credentials are unavailable and brittle if the upstream
changes. It also risks implying a partnership or endorsement that does not
exist.

## Decision

Ship a **bundled mock REST API** (`ops/mockapi/server.py`, stdlib only) that
serves the synthetic product catalog with cursor pagination. The extractor is
written against a generic paginated JSON contract so a real client can point it
at their own endpoint. Documentation and UI copy must state that the demo source
is synthetic and that no real third-party integration is claimed.

## Consequences

- The demo is fully reproducible offline.
- The extractor contract is realistic (pagination + auth header + retries) and
  reusable, without pretending to talk to a real SaaS.
- Any future real integration lives behind the same interface and needs no
  changes to the pipeline.
