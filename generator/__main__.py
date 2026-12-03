"""CLI entry point for the synthetic dataset generator."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from generator.config import GenerateConfig
from generator.generate import generate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Generate the DataHarbor synthetic dataset.")
    parser.add_argument("--out-dir", type=Path, default=Path("data"))
    parser.add_argument("--order-lines", type=int, default=1_000_000)
    parser.add_argument("--months", type=int, default=36)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--customers", type=int, default=5_000)
    parser.add_argument("--products", type=int, default=800)
    parser.add_argument("--stores", type=int, default=12)
    parser.add_argument("--end-date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Generate the dataset and print a compact summary."""
    args = parse_args(argv)
    config = GenerateConfig(
        out_dir=args.out_dir,
        order_lines=args.order_lines,
        months=args.months,
        seed=args.seed,
        end_date=args.end_date,
        customers=args.customers,
        products=args.products,
        stores=args.stores,
    )
    manifest = generate(config)
    if not args.quiet:
        summary = {
            "out_dir": str(config.out_dir),
            "counts": manifest.counts,
            "defects": {name: defect["count"] for name, defect in manifest.defects.items()},
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
