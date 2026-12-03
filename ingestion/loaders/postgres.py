"""Idempotent append-only raw loader.

Idempotency contract: every source row gets a deterministic ``_row_hash`` over
business columns and the raw table has ``UNIQUE (_source, _row_hash)``. Re-running
the same file or a resent duplicate therefore inserts zero new rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from ingestion.models import Batch, row_hash

TECHNICAL_COLUMNS = ["_batch_id", "_loaded_at", "_source", "_row_hash"]


@dataclass
class LoadResult:
    """Outcome of loading one batch."""

    rows_read: int
    rows_written: int
    rows_rejected: int
    duplicates_skipped: int


class RawLoader:
    """Create raw tables on demand and load batches idempotently."""

    def __init__(self, url: str, schema: str = "raw") -> None:
        self.url = url
        self.schema = schema

    def _table(self, entity: str) -> sql.Identifier:
        return sql.Identifier(self.schema, entity)

    def _business_columns(self, batch: Batch) -> list[str]:
        columns = [column for column in batch.columns if column not in TECHNICAL_COLUMNS]
        for column in columns:
            if column.startswith("_"):
                raise ValueError(f"business column may not start with underscore: {column}")
        return columns

    def ensure_table(self, entity: str, columns: list[str]) -> None:
        """Create the raw table if needed and add any new columns."""
        if not columns:
            raise ValueError(f"no columns to create for raw.{entity}")
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass(%s)", (f"{self.schema}.{entity}",))
            row = cur.fetchone()
            exists = row is not None and row[0] is not None
            if not exists:
                column_defs = sql.SQL(", ").join(
                    sql.SQL("{} text").format(sql.Identifier(name)) for name in columns
                )
                cur.execute(
                    sql.SQL(
                        "CREATE TABLE {} ("
                        "{}, "
                        "_batch_id text NOT NULL, "
                        "_loaded_at timestamptz NOT NULL DEFAULT now(), "
                        "_source text NOT NULL, "
                        "_row_hash text NOT NULL, "
                        "CONSTRAINT {} UNIQUE (_source, _row_hash)"
                        ")"
                    ).format(
                        self._table(entity),
                        column_defs,
                        sql.Identifier(f"uq_{entity}_source_row_hash"),
                    )
                )
            else:
                for name in columns:
                    cur.execute(
                        sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS {} text").format(
                            self._table(entity), sql.Identifier(name)
                        )
                    )
                cur.execute(
                    sql.SQL(
                        "CREATE UNIQUE INDEX IF NOT EXISTS {} ON {} (_source, _row_hash)"
                    ).format(
                        sql.Identifier(f"uq_{entity}_source_row_hash"),
                        self._table(entity),
                    )
                )
            cur.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {} USING brin (_loaded_at)").format(
                    sql.Identifier(f"{entity}_loaded_brin"), self._table(entity)
                )
            )

    def load(self, batch: Batch, run_id: str) -> LoadResult:
        """Load a batch, skipping duplicates, and persist rejected rows."""
        columns = self._business_columns(batch)
        unique_rows: dict[str, dict[str, Any]] = {}
        for row in batch.rows:
            digest = row_hash(row, columns)
            unique_rows.setdefault(digest, row)

        if not columns or not unique_rows:
            self._write_rejected(run_id, batch)
            return LoadResult(
                rows_read=len(batch.rows) + len(batch.rejected),
                rows_written=0,
                rows_rejected=len(batch.rejected),
                duplicates_skipped=0,
            )

        self.ensure_table(batch.entity, columns)
        hashes = list(unique_rows)

        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            existing: set[str] = set()
            if hashes:
                cur.execute(
                    sql.SQL("SELECT _row_hash FROM {} WHERE _source = %s AND _row_hash = ANY(%s)").format(
                        self._table(batch.entity)
                    ),
                    (batch.source, hashes),
                )
                existing = {row[0] for row in cur.fetchall()}

            new_hashes = [digest for digest in hashes if digest not in existing]
            if new_hashes:
                insert = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
                    self._table(batch.entity),
                    sql.SQL(", ").join(
                        [sql.Identifier(name) for name in columns]
                        + [
                            sql.Identifier("_batch_id"),
                            sql.Identifier("_source"),
                            sql.Identifier("_row_hash"),
                        ]
                    ),
                    sql.SQL(", ").join(sql.Placeholder() * (len(columns) + 3)),
                )
                payload = [
                    (
                        *(unique_rows[digest].get(name) for name in columns),
                        batch.batch_id,
                        batch.source,
                        digest,
                    )
                    for digest in new_hashes
                ]
                cur.executemany(insert, payload)

        self._write_rejected(run_id, batch)
        return LoadResult(
            rows_read=len(batch.rows) + len(batch.rejected),
            rows_written=len(new_hashes),
            rows_rejected=len(batch.rejected),
            duplicates_skipped=len(existing) + (len(hashes) - len(unique_rows)),
        )

    def _write_rejected(self, run_id: str, batch: Batch) -> None:
        if not batch.rejected:
            return
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO meta.rejected_rows
                    (run_id, source, batch_id, row_hash, reason, payload)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        run_id,
                        batch.source,
                        batch.batch_id,
                        row_hash(rejected.row, batch.columns) if batch.columns else None,
                        rejected.reason,
                        Jsonb({"row": rejected.row, "details": rejected.details}),
                    )
                    for rejected in batch.rejected
                ],
            )

    def missing_keys(
        self, entity: str, source: str, key_columns: list[str], source_keys: set[tuple[Any, ...]]
    ) -> set[tuple[Any, ...]]:
        """Return source keys absent from the raw table (hard deletes)."""
        if not key_columns:
            return set()
        idents = [sql.Identifier(name) for name in key_columns]
        statement = sql.SQL("SELECT DISTINCT {} FROM {} WHERE _source = %s").format(
            sql.SQL(", ").join(idents), self._table(entity)
        )
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(statement, (source,))
            warehouse_keys = {tuple(row) for row in cur.fetchall()}
        return source_keys - warehouse_keys
