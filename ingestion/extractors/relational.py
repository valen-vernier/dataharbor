"""Incremental relational (ERP) extractor with full-key reconciliation."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from ingestion.contracts.schema import SourceContract
from ingestion.extractors.common import normalize_row
from ingestion.models import Batch, RejectedRow, deterministic_batch_id


class RelationalExtractor:
    """Read a table from a relational source incrementally by a watermark.

    Hard deletes cannot be seen by an incremental watermark query. The pipeline
    calls :meth:`fetch_all_keys` periodically and compares against the raw
    warehouse keys, recording missing keys in ``meta.source_deletions``
    (raw stays append-only; the reconciliation is observational).
    """

    def __init__(
        self,
        url: str,
        table: str,
        contract: SourceContract,
        schema: str = "erp",
        source: str = "erp",
        batch_size: int = 50_000,
    ) -> None:
        self.url = url
        self.table = table
        self.schema = schema
        self.source = source
        self.contract = contract
        self.batch_size = batch_size

    def _query(self, since: datetime | None) -> tuple[str, list[Any]]:
        base = sql.SQL("SELECT * FROM {}.{}").format(
            sql.Identifier(self.schema), sql.Identifier(self.table)
        )
        if since is not None and self.contract.watermark:
            statement = sql.SQL("{} WHERE {} > %s ORDER BY {}").format(
                base,
                sql.Identifier(self.contract.watermark),
                sql.Identifier(self.contract.watermark),
            )
            return statement.as_string(), [since]
        if self.contract.watermark:
            statement = sql.SQL("{} ORDER BY {}").format(
                base, sql.Identifier(self.contract.watermark)
            )
            return statement.as_string(), []
        return base.as_string(), []

    def extract(self, since: datetime | None = None) -> Iterable[Batch]:
        """Yield one or more batches of changed rows."""
        statement, params = self._query(since)
        rows: list[dict[str, Any]] = []
        rejected: list[RejectedRow] = []
        max_watermark: datetime | None = None
        watermark_column = self.contract.watermark

        with psycopg.connect(self.url, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(statement, params)
            for raw in cur:
                raw = dict(raw)
                if watermark_column and raw.get(watermark_column) is not None:
                    value = raw[watermark_column]
                    if isinstance(value, datetime) and (
                        max_watermark is None or value > max_watermark
                    ):
                        max_watermark = value
                row, error = normalize_row(raw, self.contract)
                if error is not None:
                    rejected.append(error)
                elif row is not None:
                    rows.append(row)
                if len(rows) >= self.batch_size:
                    yield self._batch(rows, rejected, max_watermark, since)
                    rows, rejected = [], []

        if rows or rejected:
            yield self._batch(rows, rejected, max_watermark, since)

    def _batch(
        self,
        rows: list[dict[str, Any]],
        rejected: list[RejectedRow],
        max_watermark: datetime | None,
        since: datetime | None,
    ) -> Batch:
        batch_id = deterministic_batch_id(
            self.contract.source,
            [str(since), str(max_watermark), str(len(rows)), str(len(rejected))],
        )
        return Batch(
            source=self.contract.source,
            entity=self.contract.entity,
            batch_id=batch_id,
            rows=rows,
            rejected=rejected,
            metadata={
                "table": f"{self.schema}.{self.table}",
                "watermark": max_watermark.isoformat() if max_watermark else None,
                "since": since.isoformat() if since else None,
                "rows_read": len(rows) + len(rejected),
            },
        )

    def fetch_all_keys(self) -> set[tuple[Any, ...]]:
        """Return the full set of natural keys for hard-delete reconciliation."""
        if not self.contract.primary_key:
            return set()
        columns = [sql.Identifier(name) for name in self.contract.primary_key]
        statement = sql.SQL("SELECT {} FROM {}.{}").format(
            sql.SQL(", ").join(columns),
            sql.Identifier(self.schema),
            sql.Identifier(self.table),
        )
        with psycopg.connect(self.url) as conn, conn.cursor() as cur:
            cur.execute(statement.as_string())
            return {tuple(row) for row in cur.fetchall()}
