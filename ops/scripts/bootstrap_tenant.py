"""Create an isolated schema set and roles for one DataHarbor tenant."""

from __future__ import annotations

import argparse
import os
import re
from dataclasses import dataclass

import psycopg
from psycopg import sql

TENANT_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
RESERVED_TENANTS = {"demo", "postgres", "public", "information_schema", "pg_catalog"}
SCHEMA_SUFFIXES = ("raw", "staging", "core", "marts", "meta", "bi")
ROLE_SUFFIXES = ("ingest", "transform", "reader")

META_DDL = (
    """
    CREATE TABLE IF NOT EXISTS __META__.pipeline_runs (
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
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS pipeline_runs_stage_started_brin
        ON __META__.pipeline_runs USING brin (started_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.rejected_rows (
        id          bigserial   PRIMARY KEY,
        run_id      text        NOT NULL,
        source      text        NOT NULL,
        batch_id    text,
        row_hash    text,
        reason      text        NOT NULL,
        payload     jsonb       NOT NULL DEFAULT '{}'::jsonb,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS rejected_rows_reason_idx
        ON __META__.rejected_rows (reason)
    """,
    """
    CREATE INDEX IF NOT EXISTS rejected_rows_source_idx
        ON __META__.rejected_rows (source, created_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.schema_drift (
        id           bigserial   PRIMARY KEY,
        run_id       text        NOT NULL,
        source       text        NOT NULL,
        column_name  text        NOT NULL,
        drift_type   text        NOT NULL,
        expected     text,
        observed     text,
        severity     text        NOT NULL CHECK (severity IN ('info', 'warn', 'error')),
        created_at   timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS schema_drift_source_idx
        ON __META__.schema_drift (source, created_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.dq_results (
        id          bigserial   PRIMARY KEY,
        run_id      text        NOT NULL,
        check_name  text        NOT NULL,
        layer       text        NOT NULL,
        status      text        NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
        observed    text,
        expected    text,
        details     jsonb       NOT NULL DEFAULT '{}'::jsonb,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS dq_results_check_idx
        ON __META__.dq_results (check_name, created_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS dq_results_status_idx
        ON __META__.dq_results (status, created_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.source_profiles (
        id          bigserial   PRIMARY KEY,
        run_id      text        NOT NULL,
        source      text        NOT NULL,
        profile     jsonb       NOT NULL,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.batch_registry (
        source      text        NOT NULL,
        batch_id    text        NOT NULL,
        first_seen  timestamptz NOT NULL DEFAULT now(),
        row_count   bigint      NOT NULL DEFAULT 0,
        status      text        NOT NULL DEFAULT 'loaded',
        PRIMARY KEY (source, batch_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.source_deletions (
        source       text        NOT NULL,
        entity       text        NOT NULL,
        natural_key  text        NOT NULL,
        run_id       text,
        detected_at  timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (source, entity, natural_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS __META__.alerts (
        id          bigserial   PRIMARY KEY,
        run_id      text,
        channel     text        NOT NULL,
        severity    text        NOT NULL,
        subject     text        NOT NULL,
        body        text,
        delivered   boolean     NOT NULL DEFAULT false,
        error       text,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
)


@dataclass(frozen=True)
class TenantBootstrapResult:
    """Names created for a tenant."""

    tenant: str
    roles: dict[str, str]
    schemas: dict[str, str]


def validate_tenant(tenant: str) -> str:
    """Return a safe tenant prefix or raise a clear error."""
    normalized = tenant.strip().lower()
    if not TENANT_RE.fullmatch(normalized):
        raise ValueError("tenant must match ^[a-z][a-z0-9_]{1,39}$")
    if normalized in RESERVED_TENANTS:
        raise ValueError(f"tenant name {normalized!r} is reserved")
    return normalized


def _role_names(tenant: str) -> dict[str, str]:
    return {suffix: f"{tenant}_{suffix}" for suffix in ROLE_SUFFIXES}


def _schema_names(tenant: str) -> dict[str, str]:
    return {suffix: f"{tenant}_{suffix}" for suffix in SCHEMA_SUFFIXES}


def _execute(conn: psycopg.Connection, statement: sql.SQL | sql.Composed) -> None:
    with conn.cursor() as cur:
        cur.execute(statement)


def _ensure_meta_tables(
    conn: psycopg.Connection,
    *,
    meta_schema: str,
    ingest_role: str,
    transform_role: str,
    reader_role: str,
) -> None:
    _execute(conn, sql.SQL("set role {}").format(sql.Identifier(ingest_role)))
    try:
        with conn.cursor() as cur:
            for statement in META_DDL:
                cur.execute(statement.replace("__META__", meta_schema))
    finally:
        _execute(conn, sql.SQL("reset role"))

    _execute(
        conn,
        sql.SQL("grant select, insert, update, delete on all tables in schema {} to {}").format(
            sql.Identifier(meta_schema), sql.Identifier(transform_role)
        ),
    )
    _execute(
        conn,
        sql.SQL("grant select on all tables in schema {} to {}").format(
            sql.Identifier(meta_schema), sql.Identifier(reader_role)
        ),
    )
    _execute(
        conn,
        sql.SQL("grant usage, select on all sequences in schema {} to {}, {}").format(
            sql.Identifier(meta_schema),
            sql.Identifier(transform_role),
            sql.Identifier(reader_role),
        ),
    )


def _ensure_role(conn: psycopg.Connection, role: str, password: str) -> None:
    with conn.cursor() as cur:
        cur.execute("select 1 from pg_roles where rolname = %s", (role,))
        exists = cur.fetchone() is not None
    if exists:
        _execute(
            conn,
            sql.SQL("alter role {} with login password {}").format(
                sql.Identifier(role), sql.Literal(password)
            ),
        )
        return
    _execute(
        conn,
        sql.SQL("create role {} with login password {}").format(
            sql.Identifier(role), sql.Literal(password)
        ),
    )


def bootstrap_tenant(
    admin_url: str,
    tenant: str,
    *,
    ingest_password: str,
    transform_password: str,
    reader_password: str,
) -> TenantBootstrapResult:
    """Create roles, schemas, grants and default privileges idempotently."""
    tenant = validate_tenant(tenant)
    roles = _role_names(tenant)
    schemas = _schema_names(tenant)

    with psycopg.connect(admin_url, autocommit=True) as conn:
        _ensure_role(conn, roles["ingest"], ingest_password)
        _ensure_role(conn, roles["transform"], transform_password)
        _ensure_role(conn, roles["reader"], reader_password)

        for suffix, schema_name in schemas.items():
            owner = roles["ingest"] if suffix in {"raw", "meta"} else roles["transform"]
            _execute(
                conn,
                sql.SQL("create schema if not exists {} authorization {}").format(
                    sql.Identifier(schema_name), sql.Identifier(owner)
                ),
            )
            _execute(
                conn,
                sql.SQL("alter schema {} owner to {}").format(
                    sql.Identifier(schema_name), sql.Identifier(owner)
                ),
            )

        _execute(
            conn,
            sql.SQL("grant usage on schema {}, {} to {}").format(
                sql.Identifier(schemas["raw"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["ingest"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant create on schema {}, {} to {}").format(
                sql.Identifier(schemas["raw"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["ingest"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant usage on schema {}, {} to {}").format(
                sql.Identifier(schemas["raw"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["transform"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant usage, create on schema {}, {}, {}, {} to {}").format(
                sql.Identifier(schemas["staging"]),
                sql.Identifier(schemas["core"]),
                sql.Identifier(schemas["marts"]),
                sql.Identifier(schemas["bi"]),
                sql.Identifier(roles["transform"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant select, insert, update, delete on all tables in schema {} to {}").format(
                sql.Identifier(schemas["meta"]), sql.Identifier(roles["transform"])
            ),
        )
        _execute(
            conn,
            sql.SQL("grant usage, select on all sequences in schema {} to {}").format(
                sql.Identifier(schemas["meta"]), sql.Identifier(roles["transform"])
            ),
        )
        _execute(
            conn,
            sql.SQL("grant usage on schema {}, {}, {}, {} to {}").format(
                sql.Identifier(schemas["core"]),
                sql.Identifier(schemas["marts"]),
                sql.Identifier(schemas["bi"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["reader"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant select on all tables in schema {}, {}, {}, {} to {}").format(
                sql.Identifier(schemas["core"]),
                sql.Identifier(schemas["marts"]),
                sql.Identifier(schemas["bi"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["reader"]),
            ),
        )
        _execute(
            conn,
            sql.SQL("grant usage, select on all sequences in schema {} to {}").format(
                sql.Identifier(schemas["meta"]), sql.Identifier(roles["reader"])
            ),
        )

        _execute(
            conn,
            sql.SQL(
                "alter default privileges for role {} in schema {}, {} grant select on tables to {}"
            ).format(
                sql.Identifier(roles["ingest"]),
                sql.Identifier(schemas["raw"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["transform"]),
            ),
        )
        _execute(
            conn,
            sql.SQL(
                "alter default privileges for role {} in schema {} grant select on tables to {}"
            ).format(
                sql.Identifier(roles["ingest"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["reader"]),
            ),
        )
        _execute(
            conn,
            sql.SQL(
                "alter default privileges for role {} in schema {} "
                "grant insert, update, delete on tables to {}"
            ).format(
                sql.Identifier(roles["ingest"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["transform"]),
            ),
        )
        _execute(
            conn,
            sql.SQL(
                "alter default privileges for role {} in schema {} "
                "grant usage, select on sequences to {}, {}"
            ).format(
                sql.Identifier(roles["ingest"]),
                sql.Identifier(schemas["meta"]),
                sql.Identifier(roles["transform"]),
                sql.Identifier(roles["reader"]),
            ),
        )
        _execute(
            conn,
            sql.SQL(
                "alter default privileges for role {} in schema {}, {}, {}, {} "
                "grant select on tables to {}"
            ).format(
                sql.Identifier(roles["transform"]),
                sql.Identifier(schemas["staging"]),
                sql.Identifier(schemas["core"]),
                sql.Identifier(schemas["marts"]),
                sql.Identifier(schemas["bi"]),
                sql.Identifier(roles["reader"]),
            ),
        )

        _ensure_meta_tables(
            conn,
            meta_schema=schemas["meta"],
            ingest_role=roles["ingest"],
            transform_role=roles["transform"],
            reader_role=roles["reader"],
        )

    return TenantBootstrapResult(tenant=tenant, roles=roles, schemas=schemas)


def main(argv: list[str] | None = None) -> int:
    """Create a tenant from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant", help="lowercase tenant prefix, e.g. acme")
    parser.add_argument(
        "--admin-url",
        default=os.environ.get(
            "DH_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/dataharbor"
        ),
    )
    parser.add_argument("--ingest-password", default=os.environ.get("DH_INGEST_PASSWORD"))
    parser.add_argument("--transform-password", default=os.environ.get("DH_TRANSFORM_PASSWORD"))
    parser.add_argument("--reader-password", default=os.environ.get("DH_READER_PASSWORD"))
    args = parser.parse_args(argv)

    if not args.ingest_password or not args.transform_password or not args.reader_password:
        parser.error(
            "set --ingest-password, --transform-password and --reader-password "
            "(or the matching DH_*_PASSWORD environment variables)"
        )

    result = bootstrap_tenant(
        args.admin_url,
        args.tenant,
        ingest_password=args.ingest_password,
        transform_password=args.transform_password,
        reader_password=args.reader_password,
    )
    print(
        f"tenant={result.tenant} "
        + " ".join(f"{name}={value}" for name, value in result.schemas.items())
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
