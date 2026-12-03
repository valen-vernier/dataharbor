"""Repository for observability and data-quality metadata."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


def new_run_id(stage: str) -> str:
    """Build a sortable, unique run id."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return f"{stage}-{stamp}-{uuid.uuid4().hex[:8]}"


class MetaRepository:
    """Read/write access to the ``meta`` schema."""

    def __init__(self, url: str) -> None:
        self.url = url

    def start_run(self, run_id: str, stage: str, details: dict[str, Any] | None = None) -> None:
        """Insert a running pipeline_runs row."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.pipeline_runs (run_id, stage, status, details)
                VALUES (%s, %s, 'running', %s)
                ON CONFLICT (run_id) DO NOTHING
                """,
                (run_id, stage, Jsonb(details or {})),
            )

    def finish_run(
        self,
        run_id: str,
        status: str,
        *,
        rows_read: int = 0,
        rows_written: int = 0,
        rows_rejected: int = 0,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Mark a run finished with counts and duration."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE meta.pipeline_runs
                SET status = %s,
                    rows_read = %s,
                    rows_written = %s,
                    rows_rejected = %s,
                    finished_at = now(),
                    duration_ms = (
                        EXTRACT(EPOCH FROM (now() - started_at)) * 1000
                    )::bigint,
                    details = details || %s
                WHERE run_id = %s
                """,
                (status, rows_read, rows_written, rows_rejected, Jsonb(details or {}), run_id),
            )

    def save_profile(self, run_id: str, source: str, profile: dict[str, Any]) -> None:
        """Persist a full profile payload."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO meta.source_profiles (run_id, source, profile) VALUES (%s, %s, %s)",
                (run_id, source, Jsonb(profile)),
            )

    def previous_profile(self, source: str) -> dict[str, Any] | None:
        """Return the most recent profile for a source, if any."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT profile FROM meta.source_profiles
                WHERE source = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (source,),
            )
            row = cur.fetchone()
        return row[0] if row else None

    def save_drift(self, run_id: str, source: str, drifts: list[Any]) -> None:
        """Persist schema-drift entries (objects with ``to_dict``)."""
        if not drifts:
            return
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO meta.schema_drift
                    (run_id, source, column_name, drift_type, expected, observed, severity)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        run_id,
                        source,
                        drift.column_name,
                        drift.drift_type,
                        drift.expected,
                        drift.observed,
                        drift.severity,
                    )
                    for drift in drifts
                ],
            )

    def record_batch(
        self, source: str, batch_id: str, row_count: int, status: str = "loaded"
    ) -> None:
        """Upsert the batch registry (observability, not idempotency)."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.batch_registry (source, batch_id, row_count, status)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (source, batch_id) DO UPDATE SET
                    row_count = EXCLUDED.row_count,
                    status = EXCLUDED.status
                """,
                (source, batch_id, row_count, status),
            )

    def recent_volumes(self, stage: str, limit: int = 20) -> list[int]:
        """Return recent successful row-written counts for anomaly detection."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT rows_written FROM meta.pipeline_runs
                WHERE stage = %s AND status = 'success'
                ORDER BY finished_at DESC NULLS LAST
                LIMIT %s
                """,
                (stage, limit),
            )
            return [int(row[0]) for row in cur.fetchall()]

    def record_deletions(
        self, run_id: str, source: str, entity: str, keys: list[tuple[Any, ...]]
    ) -> None:
        """Record source keys that disappeared (hard-delete reconciliation)."""
        if not keys:
            return
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO meta.source_deletions (source, entity, natural_key, run_id)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (source, entity, natural_key) DO UPDATE SET
                    detected_at = now(), run_id = EXCLUDED.run_id
                """,
                [(source, entity, "|".join(map(str, key)), run_id) for key in keys],
            )

    def save_dq_result(
        self,
        run_id: str,
        check_name: str,
        layer: str,
        status: str,
        observed: str | None,
        expected: str | None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Persist a single data-quality result."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.dq_results
                    (run_id, check_name, layer, status, observed, expected, details)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (run_id, check_name, layer, status, observed, expected, Jsonb(details or {})),
            )

    def record_alert(
        self,
        run_id: str | None,
        channel: str,
        severity: str,
        subject: str,
        body: str,
        delivered: bool,
        error: str | None = None,
    ) -> None:
        """Persist an alert attempt."""
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.alerts
                    (run_id, channel, severity, subject, body, delivered, error)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (run_id, channel, severity, subject, body, delivered, error),
            )
