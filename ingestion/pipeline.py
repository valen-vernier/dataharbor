"""Ingestion pipeline: extract -> profile -> contract -> idempotent load."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ingestion.config import Settings
from ingestion.contracts.loader import ContractError, load_contracts
from ingestion.extractors.base import Extractor
from ingestion.extractors.files import FileDropExtractor
from ingestion.extractors.relational import RelationalExtractor
from ingestion.extractors.rest import RestApiExtractor
from ingestion.loaders.meta import MetaRepository, new_run_id
from ingestion.loaders.postgres import RawLoader
from ingestion.profiling.profile import detect_drift, profile_batch, validate_contract


@dataclass
class SourceSummary:
    """Per-source ingestion outcome."""

    source: str
    batches: int = 0
    rows_read: int = 0
    rows_written: int = 0
    rows_rejected: int = 0
    duplicates_skipped: int = 0
    drift: int = 0
    violations: int = 0
    status: str = "success"

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class PipelineSummary:
    """Aggregate ingestion outcome."""

    sources: list[SourceSummary] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "sources": [source.to_dict() for source in self.sources],
        }


class IngestionPipeline:
    """Run the ingestion pipeline for one or more sources."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.contracts = load_contracts(settings.contracts_dir)
        self.meta = MetaRepository(settings.ingest_url)
        self.loader = RawLoader(settings.ingest_url)

    def build_extractors(self) -> list[Extractor]:
        """Instantiate the configured extractors."""
        extractors: list[Extractor] = [
            FileDropExtractor(self.settings.incoming_dir, self.contracts),
            RelationalExtractor(
                self.settings.ingest_url,
                "stores",
                self.contracts["erp.stores"],
            ),
            RelationalExtractor(
                self.settings.ingest_url,
                "inventory_snapshot",
                self.contracts["erp.inventory_snapshot"],
            ),
            RestApiExtractor(
                self.settings.api_base_url,
                "product_catalog",
                self.contracts["api.product_catalog"],
                token=self.settings.api_token,
                page_size=self.settings.api_page_size,
                rate_limit_per_sec=self.settings.api_rate_limit_per_sec,
            ),
        ]
        return extractors

    def run(
        self,
        sources: list[str] | None = None,
        since: datetime | None = None,
        reconcile: bool = False,
    ) -> PipelineSummary:
        """Execute extraction for the selected sources (all by default)."""
        summary = PipelineSummary()
        allowed = set(sources) if sources else None
        for extractor in self.build_extractors():
            if allowed and not any(
                source == extractor.source or source.startswith(f"{extractor.source}.")
                for source in allowed
            ):
                continue
            self._run_extractor(extractor, since, reconcile, summary, allowed)
        return summary

    def _run_extractor(
        self,
        extractor: Extractor,
        since: datetime | None,
        reconcile: bool,
        summary: PipelineSummary,
        allowed: set[str] | None,
    ) -> None:
        source_summary = SourceSummary(source=extractor.source)
        summary.sources.append(source_summary)
        try:
            batches = list(extractor.extract(since))
        except Exception as exc:
            source_summary.status = "failed"
            summary.errors.append(f"{extractor.source}: extraction failed: {exc}")
            return

        for batch in batches:
            if allowed and batch.source not in allowed:
                continue
            run_id = new_run_id(f"ingest.{batch.entity}")
            self.meta.start_run(
                run_id, f"ingest.{batch.entity}", {"source": batch.source, "batch_id": batch.batch_id}
            )
            try:
                profiles = profile_batch(batch)
                previous = self.meta.previous_profile(batch.source)
                if batch.rows:
                    drifts = detect_drift(
                        batch, self.contracts[batch.source], profiles, previous
                    )
                    violations = validate_contract(
                        batch, self.contracts[batch.source], profiles
                    )
                else:
                    drifts = []
                    violations = []
                self.meta.save_profile(
                    run_id,
                    batch.source,
                    {
                        "run_id": run_id,
                        "rows": len(batch.rows),
                        "batch_id": batch.batch_id,
                        "columns": {name: profile.to_dict() for name, profile in profiles.items()},
                        "metadata": batch.metadata,
                    },
                )
                self.meta.save_drift(run_id, batch.source, drifts)

                source_summary.batches += 1
                source_summary.drift += len(drifts)
                source_summary.violations += len(violations)

                blocking: list[Any] = [
                    violation for violation in violations if violation.severity == "error"
                ]
                blocking += [drift for drift in drifts if drift.severity == "error"]
                if blocking:
                    message = "; ".join(
                        getattr(item, "detail", None) or getattr(item, "drift_type", "")
                        + " "
                        + getattr(item, "column_name", "")
                        for item in blocking
                    )
                    self.meta.finish_run(
                        run_id,
                        "failed",
                        rows_read=len(batch.rows) + len(batch.rejected),
                        rows_rejected=len(batch.rejected),
                        details={"source": batch.source, "contract_error": message},
                    )
                    summary.errors.append(f"{batch.source} ({batch.batch_id}): {message}")
                    source_summary.status = "failed"
                    continue

                result = self.loader.load(batch, run_id)
                self.meta.finish_run(
                    run_id,
                    "success",
                    rows_read=result.rows_read,
                    rows_written=result.rows_written,
                    rows_rejected=result.rows_rejected,
                    details={
                        "source": batch.source,
                        "batch_id": batch.batch_id,
                        "duplicates_skipped": result.duplicates_skipped,
                        "drift": len(drifts),
                        "warnings": len(violations),
                    },
                )
                self.meta.record_batch(batch.source, batch.batch_id, result.rows_written)
                source_summary.rows_read += result.rows_read
                source_summary.rows_written += result.rows_written
                source_summary.rows_rejected += result.rows_rejected
                source_summary.duplicates_skipped += result.duplicates_skipped
            except Exception as exc:
                self.meta.finish_run(
                    run_id,
                    "failed",
                    details={"source": batch.source, "error": str(exc)},
                )
                summary.errors.append(f"{batch.source} ({batch.batch_id}): {exc}")
                source_summary.status = "failed"

        if isinstance(extractor, RelationalExtractor) and (
            allowed is None or extractor.contract.source in allowed
        ):
            self._reconcile(extractor, reconcile)
        if source_summary.status == "failed":
            summary.errors.append(f"{extractor.source}: one or more batches failed")

    def _reconcile(self, extractor: RelationalExtractor, force: bool) -> None:
        """Record source keys that disappeared (hard deletes) in meta."""
        if not extractor.contract.primary_key:
            return
        try:
            source_keys = extractor.fetch_all_keys()
        except Exception:
            return
        missing = self.loader.missing_keys(
            extractor.contract.entity,
            extractor.contract.source,
            extractor.contract.primary_key,
            source_keys,
        )
        if missing:
            run_id = new_run_id("reconcile")
            self.meta.start_run(run_id, "reconcile", {"source": extractor.contract.source})
            self.meta.record_deletions(
                run_id, extractor.contract.source, extractor.contract.entity, list(missing)
            )
            self.meta.finish_run(
                run_id,
                "success",
                details={"source": extractor.contract.source, "deleted_keys": len(missing)},
            )


__all__ = ["ContractError", "IngestionPipeline", "PipelineSummary", "SourceSummary"]
