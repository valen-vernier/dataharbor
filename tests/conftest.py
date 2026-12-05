"""Fixtures for live-PostgreSQL integration tests."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row


@pytest.fixture(scope="session")
def dwh_url() -> str:
    """Return a working warehouse URL or skip the integration test."""
    url = os.environ.get(
        "DH_TRANSFORM_URL",
        "postgresql://dh_transform:transform_pw@localhost:5432/dataharbor",
    )
    try:
        with psycopg.connect(url, connect_timeout=3) as conn, conn.cursor() as cur:
            cur.execute("select 1 from core.fact_sales limit 1")
    except psycopg.Error as exc:
        pytest.skip(f"warehouse is not available: {exc}")
    return url


@pytest.fixture
def query(dwh_url: str) -> Callable[[str, tuple[Any, ...] | None], list[dict[str, Any]]]:
    """Return a helper that runs a read-only query against the warehouse."""

    def _query(sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with psycopg.connect(dwh_url, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    return _query
