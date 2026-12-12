"""Tests for the synthetic generator and its defect manifest."""

from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from pathlib import Path

from generator.config import GenerateConfig
from generator.generate import DEFECTS, _order_unit_price, generate, valid_cuit


def _config(tmp_path: Path, seed: int = 7) -> GenerateConfig:
    return GenerateConfig(
        out_dir=tmp_path,
        order_lines=400,
        months=6,
        seed=seed,
        customers=120,
        products=60,
        stores=4,
        inventory_months=3,
        inventory_products_per_store=10,
    )


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_manifest_lists_every_defect_with_positive_count(tmp_path: Path) -> None:
    manifest = generate(_config(tmp_path))
    payload = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    assert payload["synthetic"] is True
    assert set(payload["defects"]) == set(DEFECTS)
    for name, defect in payload["defects"].items():
        assert defect["count"] > 0, f"seeded defect {name} was not generated"
        assert defect["detection"]
    assert manifest.counts["order_lines"] == 400


def test_order_files_and_counts(tmp_path: Path) -> None:
    manifest = generate(_config(tmp_path))
    order_line_rows = 0
    order_files = [f for f in manifest.files["orders"] if "_resend" not in f]
    assert len(order_files) == manifest.config.months
    for name in order_files:
        with (tmp_path / "incoming" / name).open(encoding="utf-8", newline="") as handle:
            order_line_rows += sum(1 for _ in handle) - 1
    assert order_line_rows == 400


def test_resent_file_is_identical(tmp_path: Path) -> None:
    generate(_config(tmp_path))
    incoming = tmp_path / "incoming"
    resend = sorted(incoming.glob("orders_*_resend.csv"))
    assert len(resend) == 1
    original = incoming / resend[0].name.replace("_resend", "")
    assert _checksum(resend[0]) == _checksum(original)


def test_regeneration_removes_stale_generated_files(tmp_path: Path) -> None:
    config = _config(tmp_path)
    config.ensure_dirs()
    stale_order = config.incoming_dir / "orders_2099-01.csv"
    stale_resend = config.incoming_dir / "orders_2099-01_resend.csv"
    stale_order.write_text("stale\n", encoding="utf-8")
    stale_resend.write_text("stale\n", encoding="utf-8")

    generate(config)

    assert not stale_order.exists()
    assert not stale_resend.exists()
    assert len(list(config.incoming_dir.glob("orders_*_resend.csv"))) == 1


def test_invalid_cuit_checksum_is_actually_invalid(tmp_path: Path) -> None:
    generate(_config(tmp_path))
    payload = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    invalid_ids = set(payload["defects"]["invalid_cuit"]["sample_ids"])
    invalid_count = payload["defects"]["invalid_cuit"]["count"]

    def checksum_ok(cuit: str) -> bool:
        digits = [int(c) for c in cuit]
        weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
        total = sum(d * w for d, w in zip(digits[:10], weights, strict=True))
        check = 11 - (total % 11)
        check = 0 if check == 11 else 9 if check == 10 else check
        return digits[10] == check and len(cuit) == 11

    bad = 0
    with (tmp_path / "incoming" / "customers.csv").open(encoding="utf-8-sig", newline="") as handle:
        import csv

        for row in csv.DictReader(handle):
            if row["customer_id"] in invalid_ids:
                assert not checksum_ok(row["cuit"])
                bad += 1
    assert bad >= min(invalid_count, len(invalid_ids))


def test_valid_cuit_helper() -> None:
    rng = random.Random(1)
    for _ in range(50):
        cuit = valid_cuit(rng)
        digits = [int(c) for c in cuit]
        weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
        total = sum(d * w for d, w in zip(digits[:10], weights, strict=True))
        check = 11 - (total % 11)
        check = 0 if check == 11 else 9 if check == 10 else check
        assert digits[10] == check


def test_usd_price_outliers_survive_currency_conversion() -> None:
    for factor in (0.001, 50.0, 80.0):
        price = _order_unit_price(31_650.0, "USD", factor)
        assert math.isclose(price * 1_000.0, 31_650.0 * factor)
        assert math.isclose(_order_unit_price(31_650.0, "ARS", factor), 31_650.0 * factor)


def test_generation_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    generate(_config(first, seed=99))
    generate(_config(second, seed=99))

    for name in ("customers.csv", "products.csv", "payments.csv"):
        assert _checksum(first / "incoming" / name) == _checksum(second / "incoming" / name)

    for name in sorted(p.name for p in (first / "incoming").glob("orders_*.csv")):
        assert _checksum(first / "incoming" / name) == _checksum(second / "incoming" / name)


def test_product_category_change_creates_version(tmp_path: Path) -> None:
    manifest = generate(_config(tmp_path))
    changed = manifest.defects["product_category_change"]["sample_ids"]
    assert changed
    with (tmp_path / "incoming" / "products.csv").open(encoding="utf-8", newline="") as handle:
        import csv

        rows = [row for row in csv.DictReader(handle) if row["product_id"] in set(changed)]
    by_product: dict[str, set[str]] = {}
    for row in rows:
        by_product.setdefault(row["product_id"], set()).add(row["category"])
    assert any(len(categories) >= 2 for categories in by_product.values())


def test_generated_unit_prices_are_plausible_per_currency(tmp_path: Path) -> None:
    generate(_config(tmp_path))
    prices: dict[str, list[float]] = {"ARS": [], "USD": []}
    for path in sorted((tmp_path / "incoming").glob("orders_*.csv")):
        if "_resend" in path.name:
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            import csv

            for row in csv.DictReader(handle):
                prices[row["currency"]].append(float(row["unit_price"].replace(",", ".")))

    assert len(prices["ARS"]) > 100
    assert len(prices["USD"]) > 5
    assert all(price > 0 for price in prices["ARS"] + prices["USD"])
    assert 1_000 < statistics.median(prices["ARS"]) < 1_000_000
    assert 1 < statistics.median(prices["USD"]) < 1_000

    normal_ars = [price for price in prices["ARS"] if 200 < price < 500_000]
    normal_usd = [price for price in prices["USD"] if 0.2 < price < 500]
    assert len(normal_ars) / len(prices["ARS"]) > 0.9
    assert len(normal_usd) / len(prices["USD"]) > 0.9
