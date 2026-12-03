# DataHarbor

> Mini data warehouse llave en mano para PyMEs — *a turnkey mini data warehouse
> for SMEs*.

**Estado:** en construcción por fases. Ver `AGENTS.md` para el plan y
`docs/ARCHITECTURE.md` / `docs/DATA_MODEL.md` para el diseño.

DataHarbor ingests messy SME data (CSV/XLSX, an ERP database, a REST API) into
PostgreSQL 16, models it through `raw -> staging -> core -> marts`, enforces
data quality and ships Spanish dashboards in Metabase. Orchestration is Dagster.

## Quickstart (demo)

```bash
cp .env.example .env
docker compose up --build
```

Then open:

- Dagster: http://localhost:3001
- Metabase: http://localhost:3000
- Mock API: http://localhost:8099/health

The full documentation, verified commands and known limitations live in the
Phase 9 deliverable of this repository. Nothing in this README should be read as
a verified metric until `docs/PROJECT_FACTS.md` exists and cites the command
that produced it.
