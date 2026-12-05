#!/usr/bin/env bash
# Creates least-privilege roles for the demo tenant.
# Runs once on first container start (fresh volume), but is written to be
# idempotent so it can also be re-applied with `make bootstrap-roles`.
set -euo pipefail

INGEST_PW="${DH_INGEST_PASSWORD:-ingest_pw}"
TRANSFORM_PW="${DH_TRANSFORM_PASSWORD:-transform_pw}"
READER_PW="${DH_READER_PASSWORD:-reader_pw}"
METABASE_PW="${MB_DB_PASS:-metabase_pw}"

psql -v ON_ERROR_STOP=1 \
     -v ingest_pw="$INGEST_PW" \
     -v transform_pw="$TRANSFORM_PW" \
     -v reader_pw="$READER_PW" \
     -v metabase_pw="$METABASE_PW" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
SELECT 'CREATE ROLE dh_ingest LOGIN PASSWORD ' || quote_literal(:'ingest_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dh_ingest')\gexec
SELECT 'CREATE ROLE dh_transform LOGIN PASSWORD ' || quote_literal(:'transform_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dh_transform')\gexec
SELECT 'CREATE ROLE dh_reader LOGIN PASSWORD ' || quote_literal(:'reader_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dh_reader')\gexec
SELECT 'CREATE ROLE metabase LOGIN PASSWORD ' || quote_literal(:'metabase_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'metabase')\gexec
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE SCHEMA IF NOT EXISTS raw AUTHORIZATION dh_ingest;
CREATE SCHEMA IF NOT EXISTS staging AUTHORIZATION dh_transform;
CREATE SCHEMA IF NOT EXISTS core AUTHORIZATION dh_transform;
CREATE SCHEMA IF NOT EXISTS marts AUTHORIZATION dh_transform;
CREATE SCHEMA IF NOT EXISTS meta AUTHORIZATION dh_ingest;
CREATE SCHEMA IF NOT EXISTS bi AUTHORIZATION dh_transform;
CREATE SCHEMA IF NOT EXISTS erp AUTHORIZATION postgres;

-- Ingestion can read the ERP source and write metadata results.
GRANT USAGE ON SCHEMA raw, meta, erp TO dh_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA erp TO dh_ingest;
GRANT CREATE ON SCHEMA raw, meta TO dh_ingest;

-- Transformation owns staging/core/marts/bi, reads raw, writes DQ results to meta.
GRANT USAGE, CREATE ON SCHEMA staging, core, marts, bi TO dh_transform;
GRANT USAGE ON SCHEMA raw, meta TO dh_transform;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA meta TO dh_transform;

-- BI reader is strictly read-only.
GRANT USAGE ON SCHEMA core, marts, bi, meta TO dh_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA core, marts, bi, meta TO dh_reader;

-- Future objects inherit the same grants.
ALTER DEFAULT PRIVILEGES FOR ROLE dh_ingest IN SCHEMA raw, meta
  GRANT SELECT ON TABLES TO dh_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_ingest IN SCHEMA meta
  GRANT INSERT, UPDATE, DELETE ON TABLES TO dh_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_ingest IN SCHEMA meta
  GRANT SELECT ON TABLES TO dh_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_ingest IN SCHEMA meta
  GRANT USAGE, SELECT ON SEQUENCES TO dh_transform, dh_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_ingest IN SCHEMA raw
  GRANT SELECT ON TABLES TO dh_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_transform IN SCHEMA staging, core, marts, bi
  GRANT SELECT ON TABLES TO dh_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE dh_transform IN SCHEMA meta
  GRANT SELECT ON TABLES TO dh_ingest;
SQL

# Metabase owns its own application database.
psql -v ON_ERROR_STOP=1 -v metabase_pw="$METABASE_PW" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
SELECT 'CREATE DATABASE metabase OWNER metabase'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'metabase')\gexec
SQL

echo "DataHarbor roles and schemas are ready."
