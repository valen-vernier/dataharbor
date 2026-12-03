"""CLI entry point for ingestion: ``python -m ingestion --all``."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path

from ingestion.config import get_settings
from ingestion.pipeline import IngestionPipeline


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(description="Run DataHarbor ingestion.")
    parser.add_argument("--all", action="store_true", help="Run every source (default)")
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Limit to a source, e.g. files.orders (repeatable)",
    )
    parser.add_argument("--since", type=date.fromisoformat, default=None)
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Force full-key reconciliation for relational sources",
    )
    parser.add_argument("--contracts-dir", type=Path, default=None)
    parser.add_argument("--incoming-dir", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the ingestion pipeline and print a JSON summary."""
    args = parse_args(argv)
    settings = get_settings()
    if args.contracts_dir or args.incoming_dir:
        settings = settings.model_copy(
            update={
                key: value
                for key, value in {
                    "contracts_dir": args.contracts_dir,
                    "incoming_dir": args.incoming_dir,
                }.items()
                if value is not None
            }
        )

    since: datetime | None = None
    if args.since:
        since = datetime.combine(args.since, datetime.min.time())

    sources = [] if args.all else args.source
    pipeline = IngestionPipeline(settings)
    summary = pipeline.run(sources=sources or None, since=since, reconcile=args.reconcile)
    print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    return 0 if summary.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
