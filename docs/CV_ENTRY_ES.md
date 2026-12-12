# Entrada de CV — DataHarbor (Español)

**DataHarbor — mini data warehouse llave en mano para PyMEs** (proyecto
personal de portafolio)

Diseñé y construí una plataforma de analítica de punta a punta que convierte
datos desordenados de una PyME en marts probados y listos para tableros.

- Ingesta idempotente de carpetas de archivos (CSV/XLSX), base ERP y API REST,
  con contratos de datos, perfilado, registro de filas rechazadas y detección de
  desvíos de esquema.
- Modelado del warehouse en dbt con esquema estrella Kimball: dimensiones SCD2,
  miembros inferidos, conversión ARS/USD y hechos particionados por mes.
- Ocho marts de negocio (ventas diarias y mensuales, exposición por moneda,
  margen por producto, ABC, RFM de clientes, retención por cohorte e inventario)
  y cinco tableros en español en Metabase con 17 preguntas guardadas,
  aprovisionados como código.
- Framework de calidad en Python que reconcilia cada mart contra los hechos,
  controla frescura y detecta anomalías de volumen; los resultados se persisten
  y se muestran en un tablero.
- Orquestación con Dagster (assets, schedule diario, sensor de archivos, alertas
  de fallo, backfill mensual) y bootstrap multi-tenant con roles de mínimo
  privilegio.
- Medición de performance sobre un dataset de 1.000.000 de líneas con benchmarks
  reproducibles de `EXPLAIN (ANALYZE, BUFFERS)` (medianas en caliente y en frío);
  se conservaron los índices que usaron los planes y se eliminaron índices BRIN
  medidos como no utilizados.
- Pipeline de GitHub Actions con seis jobs (lint/tipos/unitarios, integración,
  SQLFluff + dbt parse, build de Docker, smoke de Compose y escaneo de secretos),
  con regla de cero tests de integración omitidos.
- Verificado al release: `dbt build` `PASS=168`, 61 tests unitarios, 18 tests de
  integración con 0 omitidos y calidad de la demo `13 pass, 1 warn, 0 fail`.

**Stack:** Python 3.12, PostgreSQL 16, dbt, Dagster, Metabase, Polars, Pydantic,
psycopg 3, Docker Compose, Ruff, mypy, pytest, GitHub Actions.
