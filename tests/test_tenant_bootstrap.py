"""Multi-tenant schema and read-only role isolation tests."""

from __future__ import annotations

import os
import secrets
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from ops.scripts.bootstrap_tenant import bootstrap_tenant

pytestmark = pytest.mark.integration


def _role_url(admin_url: str, role: str, password: str) -> str:
    parsed = urlsplit(admin_url)
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{quote(role)}:{quote(password, safe='')}@{host}{port}"
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


def _cleanup(admin_url: str, tenant: str, roles: dict[str, str], schemas: dict[str, str]) -> None:
    with psycopg.connect(admin_url, autocommit=True) as conn, conn.cursor() as cur:
        for schema_name in schemas.values():
            cur.execute(
                sql.SQL("drop schema if exists {} cascade").format(sql.Identifier(schema_name))
            )
        for role in roles.values():
            cur.execute(sql.SQL("drop owned by {} cascade").format(sql.Identifier(role)))
            cur.execute(sql.SQL("drop role if exists {}").format(sql.Identifier(role)))


def test_bootstrap_creates_isolated_read_only_reader() -> None:
    admin_url = os.environ.get(
        "DH_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/dataharbor"
    )
    try:
        with psycopg.connect(admin_url, connect_timeout=3):
            pass
    except psycopg.Error as exc:
        pytest.skip(f"warehouse is not available: {exc}")

    suffix = secrets.token_hex(5)
    tenant_a = f"ci_{suffix}_a"
    tenant_b = f"ci_{suffix}_b"
    password = secrets.token_urlsafe(18)
    result_a = None
    result_b = None

    try:
        result_a = bootstrap_tenant(
            admin_url,
            tenant_a,
            ingest_password=password,
            transform_password=password,
            reader_password=password,
        )
        result_b = bootstrap_tenant(
            admin_url,
            tenant_b,
            ingest_password=password,
            transform_password=password,
            reader_password=password,
        )
        assert (
            bootstrap_tenant(
                admin_url,
                tenant_a,
                ingest_password=password,
                transform_password=password,
                reader_password=password,
            )
            == result_a
        )

        with psycopg.connect(admin_url) as conn, conn.cursor() as cur:
            cur.execute(
                "select table_name from information_schema.tables where table_schema = %s",
                (result_a.schemas["meta"],),
            )
            meta_tables = {row[0] for row in cur.fetchall()}
        assert {
            "pipeline_runs",
            "rejected_rows",
            "schema_drift",
            "dq_results",
            "source_profiles",
            "batch_registry",
            "source_deletions",
            "alerts",
        } <= meta_tables

        with psycopg.connect(admin_url, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute(sql.SQL("set role {}").format(sql.Identifier(result_a.roles["transform"])))
            cur.execute(
                sql.SQL("create table {}.probe (id integer primary key)").format(
                    sql.Identifier(result_a.schemas["core"])
                )
            )
            cur.execute(
                sql.SQL("insert into {}.probe values (1)").format(
                    sql.Identifier(result_a.schemas["core"])
                )
            )
            cur.execute("reset role")

        with (
            psycopg.connect(_role_url(admin_url, result_a.roles["reader"], password)) as reader_a,
            reader_a.cursor() as cur,
        ):
            cur.execute(
                sql.SQL("select count(*) from {}.probe").format(
                    sql.Identifier(result_a.schemas["core"])
                )
            )
            assert cur.fetchone() == (1,)
            cur.execute(
                sql.SQL("select count(*) from {}.pipeline_runs").format(
                    sql.Identifier(result_a.schemas["meta"])
                )
            )
            assert cur.fetchone() == (0,)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(
                    sql.SQL("create table {}.forbidden (id integer)").format(
                        sql.Identifier(result_a.schemas["core"])
                    )
                )

        with (
            psycopg.connect(_role_url(admin_url, result_b.roles["reader"], password)) as reader_b,
            reader_b.cursor() as cur,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            cur.execute(
                sql.SQL("select count(*) from {}.probe").format(
                    sql.Identifier(result_a.schemas["core"])
                )
            )
    finally:
        if result_a is not None:
            _cleanup(admin_url, tenant_a, result_a.roles, result_a.schemas)
        if result_b is not None:
            _cleanup(admin_url, tenant_b, result_b.roles, result_b.schemas)
