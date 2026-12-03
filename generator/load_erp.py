"""Load generated CSV files into the mock ERP schema.

The ERP source is a separate namespace in the demo PostgreSQL instance. In a
real deployment this would be the client's ERP database reached by
``RelationalExtractor``; here we seed it from generated CSVs.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

import psycopg


def _database_url() -> str:
    candidates = [
        os.environ.get("DH_ADMIN_URL"),
        os.environ.get("DH_TRANSFORM_URL"),
        "postgresql://postgres:postgres@localhost:5432/dataharbor",
    ]
    for candidate in candidates:
        if candidate:
            return candidate
    raise RuntimeError("No database URL configured")


def load_erp(erp_dir: Path, database_url: str | None = None) -> dict[str, int]:
    """Upsert stores and inventory snapshots into ``erp``; returns row counts."""
    url = database_url or _database_url()
    stores_path = erp_dir / "stores.csv"
    inventory_path = erp_dir / "inventory_snapshot.csv"
    if not stores_path.exists() or not inventory_path.exists():
        raise FileNotFoundError(f"Missing ERP CSVs in {erp_dir}")

    stores_rows = 0
    inventory_rows = 0
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            with stores_path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    cur.execute(
                        """
                        INSERT INTO erp.stores
                            (store_id, name, city, province, opened_at, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (store_id) DO UPDATE SET
                            name = EXCLUDED.name,
                            city = EXCLUDED.city,
                            province = EXCLUDED.province,
                            opened_at = EXCLUDED.opened_at,
                            is_active = EXCLUDED.is_active,
                            updated_at = now()
                        """,
                        (
                            row["store_id"],
                            row["name"],
                            row["city"],
                            row["province"],
                            row["opened_at"],
                            row["is_active"].lower() == "true",
                        ),
                    )
                    stores_rows += 1

            with inventory_path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    cur.execute(
                        """
                        INSERT INTO erp.inventory_snapshot
                            (snapshot_date, store_id, product_id, quantity_on_hand, unit_cost)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (snapshot_date, store_id, product_id) DO UPDATE SET
                            quantity_on_hand = EXCLUDED.quantity_on_hand,
                            unit_cost = EXCLUDED.unit_cost,
                            updated_at = now()
                        """,
                        (
                            row["snapshot_date"],
                            row["store_id"],
                            row["product_id"],
                            int(row["quantity_on_hand"]),
                            row["unit_cost"],
                        ),
                    )
                    inventory_rows += 1
        conn.commit()
    return {"stores": stores_rows, "inventory_snapshot": inventory_rows}


def main() -> int:
    """CLI: ``python -m generator.load_erp --erp-dir data/erp``."""
    import argparse

    parser = argparse.ArgumentParser(description="Load generated CSVs into the mock ERP schema.")
    parser.add_argument("--erp-dir", type=Path, default=Path("data/erp"))
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args()
    counts = load_erp(args.erp_dir, args.database_url)
    print(counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
