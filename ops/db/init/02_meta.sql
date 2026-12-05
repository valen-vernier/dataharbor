-- Meta (observability, data quality) and mock ERP source tables.
-- Created once on first container start.

SET ROLE dh_ingest;

CREATE TABLE IF NOT EXISTS meta.pipeline_runs (
    run_id          text        PRIMARY KEY,
    stage           text        NOT NULL,
    status          text        NOT NULL CHECK (status IN ('running', 'success', 'failed', 'skipped')),
    rows_read       bigint      NOT NULL DEFAULT 0,
    rows_written    bigint      NOT NULL DEFAULT 0,
    rows_rejected   bigint      NOT NULL DEFAULT 0,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    duration_ms     bigint,
    details         jsonb       NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS pipeline_runs_stage_started_brin
    ON meta.pipeline_runs USING brin (started_at);

CREATE TABLE IF NOT EXISTS meta.rejected_rows (
    id          bigserial   PRIMARY KEY,
    run_id      text        NOT NULL,
    source      text        NOT NULL,
    batch_id    text,
    row_hash    text,
    reason      text        NOT NULL,
    payload     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS rejected_rows_reason_idx ON meta.rejected_rows (reason);
CREATE INDEX IF NOT EXISTS rejected_rows_source_idx ON meta.rejected_rows (source, created_at);

CREATE TABLE IF NOT EXISTS meta.schema_drift (
    id           bigserial   PRIMARY KEY,
    run_id       text        NOT NULL,
    source       text        NOT NULL,
    column_name  text        NOT NULL,
    drift_type   text        NOT NULL,
    expected     text,
    observed     text,
    severity     text        NOT NULL CHECK (severity IN ('info', 'warn', 'error')),
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS schema_drift_source_idx ON meta.schema_drift (source, created_at);

CREATE TABLE IF NOT EXISTS meta.dq_results (
    id          bigserial   PRIMARY KEY,
    run_id      text        NOT NULL,
    check_name  text        NOT NULL,
    layer       text        NOT NULL,
    status      text        NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
    observed    text,
    expected    text,
    details     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS dq_results_check_idx ON meta.dq_results (check_name, created_at);
CREATE INDEX IF NOT EXISTS dq_results_status_idx ON meta.dq_results (status, created_at);

CREATE TABLE IF NOT EXISTS meta.source_profiles (
    id          bigserial   PRIMARY KEY,
    run_id      text        NOT NULL,
    source      text        NOT NULL,
    profile     jsonb       NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS meta.batch_registry (
    source      text        NOT NULL,
    batch_id    text        NOT NULL,
    first_seen  timestamptz NOT NULL DEFAULT now(),
    row_count   bigint      NOT NULL DEFAULT 0,
    status      text        NOT NULL DEFAULT 'loaded',
    PRIMARY KEY (source, batch_id)
);

CREATE TABLE IF NOT EXISTS meta.source_deletions (
    source       text        NOT NULL,
    entity       text        NOT NULL,
    natural_key  text        NOT NULL,
    run_id       text,
    detected_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, entity, natural_key)
);

CREATE TABLE IF NOT EXISTS meta.alerts (
    id          bigserial   PRIMARY KEY,
    run_id      text,
    channel     text        NOT NULL,
    severity    text        NOT NULL,
    subject     text        NOT NULL,
    body        text,
    delivered   boolean     NOT NULL DEFAULT false,
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

RESET ROLE;

-- Tables were created after the grants in 01_roles.sh, so re-apply them and
-- cover the bigserial sequences used by the DQ/observability tables.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA meta TO dh_transform;
GRANT SELECT ON ALL TABLES IN SCHEMA meta TO dh_reader;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA meta TO dh_transform, dh_reader;

-- Mock ERP source tables (owned by postgres; ingestion reads them).
CREATE SCHEMA IF NOT EXISTS erp;

CREATE TABLE IF NOT EXISTS erp.stores (
    store_id     text PRIMARY KEY,
    name         text NOT NULL,
    city         text NOT NULL,
    province     text NOT NULL,
    opened_at    date NOT NULL,
    is_active    boolean NOT NULL DEFAULT true,
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS erp.inventory_snapshot (
    snapshot_date      date    NOT NULL,
    store_id           text    NOT NULL,
    product_id         text    NOT NULL,
    quantity_on_hand   integer NOT NULL,
    unit_cost          numeric(14, 2) NOT NULL,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (snapshot_date, store_id, product_id)
);

GRANT USAGE ON SCHEMA erp TO dh_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA erp TO dh_ingest;
ALTER DEFAULT PRIVILEGES IN SCHEMA erp GRANT SELECT ON TABLES TO dh_ingest;
