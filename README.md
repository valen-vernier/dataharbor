# DataHarbor

> Mini data warehouse llave en mano para PyMEs — *a turnkey mini data warehouse
> for SMEs*.

**Sitio:** <https://valen-vernier.github.io/dataharbor/> · **Código:**
<https://github.com/valen-vernier/dataharbor>

**Estado:** v1.0.0. Plan por fases en `AGENTS.md`; diseño en
`docs/ARCHITECTURE.md` y `docs/DATA_MODEL.md`; métricas verificadas y comandos
que las producen en `docs/PROJECT_FACTS.md`.

DataHarbor toma datos desordenados de una PyME (CSV/XLSX, una base ERP y una API
REST), los carga de forma idempotente en PostgreSQL 16, los modela en
`raw → staging → core → marts`, controla la calidad de datos y publica tableros
en español en Metabase. La orquestación es Dagster.

---

## Español

### Qué es y por qué importa

Una PyME suele tener la información repartida entre planillas, el sistema de
gestión y algún servicio web. Armar un tablero confiable requiere resolver tres
cosas: cargar datos sucios sin duplicar, modelarlos con reglas claras y detectar
los errores en lugar de esconderlos. DataHarbor empaqueta ese trabajo en un
repositorio reproducible con un solo comando de arranque.

- **Fuentes incluidas:** carpetas de archivos (CSV/XLSX), base relacional (ERP) y
  API REST (mock incluido para la demo).
- **Modelo:** esquema estrella Kimball con dimensiones SCD2, miembros inferidos,
  hechos particionados por mes y conversión de moneda (ARS/USD).
- **Marts listos:** ventas diarias y mensuales, exposición por moneda, margen por
  producto, clasificación ABC, RFM de clientes, retención por cohorte e
  inventario.
- **Calidad:** contratos de datos, perfilado, filas rechazadas, reconciliación de
  marts, frescura y anomalías de volumen, con resultados persistidos y tablero.
- **Tableros:** 5 tableros y 17 preguntas guardadas en español, aprovisionados
  automáticamente (locale de Metabase `es`).

### Demo rápida

Requisitos: Docker con Compose.

```bash
cp .env.example .env
docker compose up --build
```

La primera ejecución genera el dataset sintético, carga el ERP, corre la
ingestión, construye dbt, ejecuta los controles de calidad y aprovisiona
Metabase. Cuando termina el servicio `pipeline`, abrí:

- Dagster: <http://localhost:3001>
- Metabase: <http://localhost:3000>
- API mock: <http://localhost:8099/health>

Credenciales de demo (definidas en `.env.example`, sólo para uso local):
`admin@dataharbor.local` / `DataHarbor123!`.

Comandos útiles:

```bash
make up        # construir y levantar el stack completo
make smoke     # resumen de punta a punta (capas, calidad, reconciliación)
make test      # tests unitarios
make lint      # ruff + mypy + sqlfluff
make down      # bajar y borrar volúmenes
```

### Arquitectura en una imagen

```
CSV/XLSX ─┐
ERP (SQL) ─┼─► ingestion ─► raw ─► staging ─► core ─► marts ─► Metabase
REST API ─┘      (idempotente)  (append) (tipado) (estrella) (negocio) (tableros)
                                    └────────── meta (runs, rechazos, DQ) ─────────┘
```

- `raw`: tablas append-only con columnas técnicas y `_row_hash` único.
- `staging`: tipado, normalización de CUIT/DNI, deduplicación y contratos.
- `core`: dimensiones, hechos particionados y snapshots (SCD2).
- `marts`: tablas de negocio con índices para los tableros.
- `meta`: ejecuciones, filas rechazadas, desvíos de esquema y resultados de DQ.

### Cómo funcionan las capas y la calidad

Cada carga calcula un hash determinista por fila y usa una restricción única
`(_source, _batch_id, _row_hash)`, así que volver a cargar el mismo lote no
duplica datos. Los contratos (`contracts/*.yml`) declaran tipos, claves,
patrones y tasas máximas de nulos; las violaciones bloqueantes van a
`meta.rejected_rows` con su motivo.

dbt construye `raw → staging → core → marts` y corre las pruebas de esquema y de
negocio. Los controles de Python reconcilian los marts contra los hechos,
verifican la frescura de `_loaded_at` y detectan anomalías de volumen. En la demo
el resultado esperado es `13 pass, 1 warn, 0 fail`: la advertencia es el defecto
sembrado de clientes que llegan tarde (`fact_sales_missing_dimensions`), no una
regresión.

### Agregar una fuente en menos de 30 líneas

El extractor de archivos descubre cualquier contrato en `contracts/` y asocia
los archivos por el nombre de la entidad. Alcanza con agregar un YAML y dejar el
archivo en `data/incoming/`:

```yaml
source: files.suppliers
entity: suppliers
description: Supplier master.
primary_key: [supplier_id, updated_at]
watermark: updated_at
on_drift: fail
columns:
  - name: supplier_id
    type: string
    required: true
    nullable: false
  - name: name
    type: string
    required: true
    nullable: false
  - name: cuit
    type: cuit
    required: true
    nullable: true
    pattern: '^\d{11}$'
  - name: updated_at
    type: date
    required: true
    nullable: false
```

Con eso la tabla `raw.suppliers` se crea y se carga de forma idempotente. Para
exponerla en los tableros se agrega el modelo de staging/core/mart en dbt.

### Pruebas y CI

- `pytest -m "not integration"`: 61 tests unitarios.
- `pytest -m integration`: 18 tests contra PostgreSQL y Metabase, con **0
  omitidos** en CI (el job falla si algo se omite).
- `dbt build`: `PASS=168` (modelos, snapshots, seeds y pruebas).
- Pipeline de GitHub Actions con 6 jobs: lint/tipos/unitarios, integración,
  sqlfluff + dbt parse, build de Docker, smoke de Compose y escaneo de secretos.

Los números y comandos exactos están en `docs/PROJECT_FACTS.md`.

### Alcance y limitaciones

DataHarbor es por lotes (no streaming) y no incluye un frontend propio: los
tableros viven en Metabase. La fuente REST de la demo es un mock incluido; un
conector real se implementa sobre el contrato existente. El locale de Metabase
soportado es `es`; no se declara `es-AR`.

### Documentación

- `docs/ARCHITECTURE.md`: arquitectura y decisiones de diseño.
- `docs/DATA_MODEL.md`: grano de cada hecho y dimensiones.
- `docs/DATA_QUALITY.md`: controles y resultados esperados.
- `docs/ORCHESTRATION.md`: assets, schedules y backfills de Dagster.
- `docs/BI.md`: aprovisionamiento de Metabase y tableros.
- `docs/perf/`: benchmarks reproducibles y comparación BRIN.
- `docs/adr/`: decisiones de arquitectura.
- `docs/DEMO_SCRIPT_ES.md`: guion de demo paso a paso.
- `docs/COMMERCIAL.md`: propuesta comercial.
- `docs/PROJECT_FACTS.md`: hechos verificados y los comandos que los producen.

Licencia: MIT (ver `LICENSE` y `docs/adr/0012-license.md`).

---

## English

A turnkey mini data warehouse for SMEs. DataHarbor ingests messy CSV/XLSX files,
a relational ERP database and a REST API into PostgreSQL 16, models them through
`raw → staging → core → marts`, enforces data quality and ships Spanish Metabase
dashboards. Dagster orchestrates the pipeline.

### Quickstart

```bash
cp .env.example .env
docker compose up --build
```

Wait for the `pipeline` service to finish, then open Dagster
(<http://localhost:3001>), Metabase (<http://localhost:3000>) and the mock API
(<http://localhost:8099/health>). Demo credentials come from `.env.example`:
`admin@dataharbor.local` / `DataHarbor123!` (local use only).

```bash
make up        # build and start the stack
make smoke     # end-to-end summary (layers, quality, reconciliation)
make test      # unit tests
make lint      # ruff + mypy + sqlfluff
make down      # stop and remove volumes
```

### How it works

- **Idempotent ingestion.** Every row gets a deterministic `_row_hash`; a unique
  constraint on `(_source, _batch_id, _row_hash)` makes reloads a no-op.
  Contracts declare types, keys, patterns and null-rate limits; blocking
  violations land in `meta.rejected_rows` with a reason.
- **Kimball star schema.** SCD2 dimensions with inferred members, facts
  range-partitioned by month, and FX conversion between ARS and USD.
- **Marts.** Daily/monthly sales, currency exposure, product margin, ABC
  classification, customer RFM, cohort retention and inventory.
- **Data quality.** Python checks reconcile every mart against the facts, verify
  freshness and detect volume anomalies; results are persisted to
  `meta.dq_results` and shown on a dashboard. The demo expects `13 pass, 1 warn,
  0 fail`; the warning is the seeded late-arriving-customer defect.
- **Dashboards.** Five Spanish dashboards with 17 saved questions, provisioned
  automatically (Metabase locale `es`).

### Adding a source in under 30 lines

Drop a contract into `contracts/`; the file extractor matches files by entity
name and the raw table is created and loaded idempotently:

```yaml
source: files.suppliers
entity: suppliers
description: Supplier master.
primary_key: [supplier_id, updated_at]
watermark: updated_at
on_drift: fail
columns:
  - name: supplier_id
    type: string
    required: true
    nullable: false
  - name: name
    type: string
    required: true
    nullable: false
  - name: cuit
    type: cuit
    required: true
    nullable: true
    pattern: '^\d{11}$'
  - name: updated_at
    type: date
    required: true
    nullable: false
```

Add the staging/core/mart dbt models to surface it in dashboards.

### Tests and CI

- Unit: `pytest -m "not integration"` → 61 tests.
- Integration: `pytest -m integration` → 18 tests against PostgreSQL and
  Metabase, with **0 skipped** in CI (the job fails on any skip).
- dbt: `PASS=168` (models, snapshots, seeds and tests).
- CI runs six jobs: lint/types/unit, integration, sqlfluff + dbt parse, Docker
  build, Compose smoke and secret scan.

Exact numbers and the commands that produce them are in
`docs/PROJECT_FACTS.md`.

### Scope

Batch only (no streaming) and no custom frontend: dashboards live in Metabase.
The REST source in the demo is a bundled mock; a real connector is implemented
on the same contract. The supported Metabase locale is `es`; `es-AR` is not
declared.

License: MIT (see `LICENSE` and `docs/adr/0012-license.md`).
