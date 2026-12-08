"""Generate a realistic-but-messy SME dataset with a machine-readable defect manifest.

The dataset is synthetic. It is intentionally seeded with the defects described
in ``DEFECTS`` so the pipeline and the tests can prove they are detected.
No figure produced here is a real-world fact.
"""

from __future__ import annotations

import csv
import json
import random
import shutil
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from faker import Faker

from generator.config import GenerateConfig

CATEGORIES: dict[str, tuple[float, float]] = {
    "Bebidas": (800.0, 6_000.0),
    "Almacén": (400.0, 3_500.0),
    "Limpieza": (300.0, 2_500.0),
    "Perfumería": (1_500.0, 12_000.0),
    "Electrónica": (8_000.0, 250_000.0),
    "Ferretería": (700.0, 25_000.0),
    "Indumentaria": (2_000.0, 40_000.0),
}

SEGMENTS = ["Retail", "Mayorista", "VIP"]

CITIES: list[tuple[str, str]] = [
    ("Buenos Aires", "CABA"),
    ("La Plata", "Buenos Aires"),
    ("Córdoba", "Córdoba"),
    ("Rosario", "Santa Fe"),
    ("Mendoza", "Mendoza"),
    ("Salta", "Salta"),
    ("Bariloche", "Río Negro"),
    ("Neuquén", "Neuquén"),
    ("Tucumán", "Tucumán"),
    ("Mar del Plata", "Buenos Aires"),
]

PAYMENT_METHODS = ["cash", "credit_card", "debit_card", "transfer", "wallet"]
CHANNELS = ["store", "online", "phone"]

DEFECTS: dict[str, str] = {
    "duplicate_customer_spelling": "Duplicate customers with different spellings",
    "mixed_date_formats": "Mixed ISO / DD-MM-YYYY date formats",
    "decimal_comma": "Decimal comma instead of decimal point",
    "product_category_change": "Products that change category over time (SCD2)",
    "missing_customer_order": "Orders referencing missing customers (late-arriving)",
    "duplicate_file": "A resent duplicate order file",
    "invalid_cuit": "Customers with invalid CUIT checksum",
    "negative_quantity": "Order lines with negative quantity",
    "price_outlier": "Order lines with extreme price outliers",
}


def valid_cuit(rng: random.Random) -> str:
    """Return a syntactically valid Argentine CUIT (check digit correct)."""
    prefix = rng.choice(["20", "23", "24", "27", "30", "33", "34"])
    body = "".join(str(rng.randint(0, 9)) for _ in range(8))
    digits = [int(c) for c in prefix + body]
    weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    total = sum(d * w for d, w in zip(digits, weights, strict=True))
    check = 11 - (total % 11)
    if check == 11:
        check = 0
    elif check == 10:
        check = 9
    return f"{prefix}{body}{check}"


def invalidate_cuit(cuit: str, rng: random.Random) -> str:
    """Flip one digit so the CUIT checksum no longer validates."""
    pos = rng.randrange(0, len(cuit) - 1)
    replacement = str((int(cuit[pos]) + rng.randint(1, 8)) % 10)
    return cuit[:pos] + replacement + cuit[pos + 1 :]


def _strip_accents(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value) if unicodedata.category(c) != "Mn")


def spelling_variant(value: str, rng: random.Random) -> str:
    """Return a plausible alternate spelling of a name."""
    choice = rng.randrange(3)
    if choice == 0:
        return value.replace(" ", "  ", 1) if " " in value else f" {value}"
    if choice == 1:
        return _strip_accents(value)
    return value.upper()


def _fmt_date(value: date, rng: random.Random) -> str:
    if rng.random() < 0.5:
        return value.isoformat()
    return value.strftime("%d/%m/%Y")


def _money(value: float, rng: random.Random, comma_prob: float) -> str:
    text = f"{value:.2f}"
    if rng.random() < comma_prob:
        return text.replace(".", ",")
    return text


def _order_unit_price(price_ars: float, currency: str, factor: float = 1.0) -> float:
    """Return a unit price in the order currency derived from the ARS base price."""
    base = price_ars / 1_000.0 if currency == "USD" else price_ars
    return base * factor


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _next_month(value: date) -> date:
    return (value.replace(day=28) + timedelta(days=4)).replace(day=1)


def _month_range(start: date, end: date) -> list[date]:
    months: list[date] = []
    cursor = _month_start(start)
    while cursor <= end:
        months.append(cursor)
        cursor = _next_month(cursor)
    return months


def _add_months(value: date, months: int) -> date:
    total = value.year * 12 + (value.month - 1) + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


@dataclass
class Customer:
    customer_id: str
    name: str
    email: str
    cuit: str
    segment: str
    city: str
    province: str
    versions: list[tuple[date, str, str]] = field(default_factory=list)


@dataclass
class ProductVersion:
    valid_from: date
    category: str
    base_price: float
    cost_price: float


@dataclass
class Product:
    product_id: str
    sku: str
    name: str
    versions: list[ProductVersion]

    def price_at(self, when: date) -> tuple[float, float, str]:
        chosen = self.versions[0]
        for version in self.versions:
            if version.valid_from <= when:
                chosen = version
        return chosen.base_price, chosen.cost_price, chosen.category


@dataclass
class Manifest:
    config: GenerateConfig
    counts: dict[str, int]
    defects: dict[str, dict[str, Any]]
    files: dict[str, list[str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": "dataharbor-synthetic",
            "synthetic": True,
            "seed": self.config.seed,
            "generated_at": datetime.now(UTC).isoformat(),
            "config": {
                "order_lines": self.config.order_lines,
                "months": self.config.months,
                "customers": self.config.customers,
                "products": self.config.products,
                "stores": self.config.stores,
                "start_date": self._start_date().isoformat(),
                "end_date": self.config.end_date.isoformat(),
            },
            "counts": self.counts,
            "defects": self.defects,
            "files": self.files,
        }

    def _start_date(self) -> date:
        return _add_months(self.config.end_date, -(self.config.months - 1))


def _build_stores(rng: random.Random) -> list[dict[str, Any]]:
    stores: list[dict[str, Any]] = []
    for idx in range(1, 13):
        city, province = CITIES[(idx - 1) % len(CITIES)]
        stores.append(
            {
                "store_id": f"ST{idx:03d}",
                "name": f"Sucursal {city} {idx}",
                "city": city,
                "province": province,
                "opened_at": date(2015, 1, 1) + timedelta(days=rng.randint(0, 2500)),
                "is_active": "true" if idx != 12 else "false",
            }
        )
    return stores


def _build_products(
    rng: random.Random, fake: Faker, count: int, start: date, end: date
) -> tuple[list[Product], list[str]]:
    products: list[Product] = []
    changed: list[str] = []
    category_names = list(CATEGORIES)
    for idx in range(1, count + 1):
        category = rng.choice(category_names)
        low, high = CATEGORIES[category]
        base_price = round(rng.uniform(low, high), 2)
        cost_price = round(base_price * rng.uniform(0.45, 0.8), 2)
        product_id = f"PROD{idx:04d}"
        name = f"{fake.word().capitalize()} {category} {idx}"
        versions = [ProductVersion(start, category, base_price, cost_price)]

        if rng.random() < 0.3:
            change_date = start + timedelta(days=rng.randint(60, max(61, (end - start).days - 10)))
            new_category = rng.choice([c for c in category_names if c != category])
            new_low, new_high = CATEGORIES[new_category]
            new_price = round(rng.uniform(new_low, new_high), 2)
            new_cost = round(new_price * rng.uniform(0.45, 0.8), 2)
            versions.append(ProductVersion(change_date, new_category, new_price, new_cost))
            changed.append(product_id)
        elif rng.random() < 0.2:
            change_date = start + timedelta(days=rng.randint(60, max(61, (end - start).days - 10)))
            versions.append(
                ProductVersion(
                    change_date,
                    category,
                    round(base_price * rng.uniform(1.05, 1.25), 2),
                    cost_price,
                )
            )

        products.append(
            Product(product_id=product_id, sku=f"SKU-{idx:05d}", name=name, versions=versions)
        )

    if not changed and products:
        product = products[0]
        change_date = start + timedelta(days=max(1, (end - start).days // 2))
        new_category = "Electrónica" if product.versions[0].category != "Electrónica" else "Bebidas"
        version = product.versions[0]
        product.versions.append(
            ProductVersion(change_date, new_category, version.base_price, version.cost_price)
        )
        changed.append(product.product_id)

    return products, changed


def _build_customers(
    rng: random.Random, fake: Faker, count: int, start: date, end: date
) -> tuple[list[Customer], dict[str, list[str]]]:
    customers: list[Customer] = []
    invalid_cuits: list[str] = []
    duplicated: list[str] = []

    for idx in range(1, count + 1):
        city, province = rng.choice(CITIES)
        cuit = valid_cuit(rng)
        customer = Customer(
            customer_id=f"CUST{idx:05d}",
            name=fake.name(),
            email=fake.email(),
            cuit=cuit,
            segment=rng.choice(SEGMENTS),
            city=city,
            province=province,
        )
        if rng.random() < 0.18:
            change_date = start + timedelta(days=rng.randint(60, max(61, (end - start).days - 10)))
            city2, _province2 = rng.choice(CITIES)
            customer.versions.append((change_date, rng.choice(SEGMENTS), city2))
        customers.append(customer)

    # Invalid CUITs: deterministic sample.
    invalid_count = max(1, int(count * 0.01))
    for customer in rng.sample(customers, invalid_count):
        customer.cuit = invalidate_cuit(customer.cuit, rng)
        invalid_cuits.append(customer.customer_id)

    # Duplicate customers with different spellings (same CUIT/email).
    dup_count = max(1, int(count * 0.01))
    next_id = count + 1
    for original in rng.sample(customers, dup_count):
        clone = Customer(
            customer_id=f"CUST{next_id:05d}",
            name=spelling_variant(original.name, rng),
            email=original.email,
            cuit=original.cuit,
            segment=original.segment,
            city=original.city,
            province=original.province,
            versions=list(original.versions),
        )
        customers.append(clone)
        duplicated.append(original.customer_id)
        next_id += 1

    return customers, {"invalid_cuits": invalid_cuits, "duplicated": duplicated}


def _write_customers(path: Path, customers: list[Customer], start: date, rng: random.Random) -> int:
    rows = 0
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "customer_id",
                "name",
                "email",
                "cuit",
                "segment",
                "city",
                "province",
                "updated_at",
            ]
        )
        for customer in customers:
            versions = sorted(customer.versions)
            previous_segment = customer.segment
            previous_city = customer.city
            current = start
            for change_date, segment, city in versions:
                writer.writerow(
                    [
                        customer.customer_id,
                        customer.name,
                        customer.email,
                        customer.cuit,
                        previous_segment,
                        previous_city,
                        customer.province,
                        current.isoformat(),
                    ]
                )
                rows += 1
                previous_segment, previous_city, current = segment, city, change_date
            writer.writerow(
                [
                    customer.customer_id,
                    customer.name,
                    customer.email,
                    customer.cuit,
                    previous_segment,
                    previous_city,
                    customer.province,
                    current.isoformat(),
                ]
            )
            rows += 1
    return rows


def _write_products(path: Path, products: list[Product]) -> int:
    rows = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["product_id", "sku", "name", "category", "base_price", "cost_price", "updated_at"]
        )
        for product in products:
            for version in product.versions:
                writer.writerow(
                    [
                        product.product_id,
                        product.sku,
                        product.name,
                        version.category,
                        f"{version.base_price:.2f}",
                        f"{version.cost_price:.2f}",
                        version.valid_from.isoformat(),
                    ]
                )
                rows += 1
    return rows


def _write_stores(path: Path, stores: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(stores[0]))
        writer.writeheader()
        writer.writerows(stores)


def _write_inventory(
    path: Path,
    rng: random.Random,
    products: list[Product],
    stores: list[dict[str, Any]],
    config: GenerateConfig,
    end: date,
) -> int:
    rows = 0
    snapshot_months = [
        _add_months(_month_start(end), -offset) for offset in range(config.inventory_months)
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["snapshot_date", "store_id", "product_id", "quantity_on_hand", "unit_cost"]
        )
        for snapshot_month in snapshot_months:
            for store in stores:
                sample = rng.sample(products, min(config.inventory_products_per_store, len(products)))
                for product in sample:
                    _base_price, cost_price, _ = product.price_at(snapshot_month)
                    writer.writerow(
                        [
                            snapshot_month.isoformat(),
                            store["store_id"],
                            product.product_id,
                            rng.randint(0, 400),
                            f"{cost_price:.2f}",
                        ]
                    )
                    rows += 1
    return rows


def _write_api_catalog(path: Path, products: list[Product]) -> None:
    payload = []
    for product in products:
        for version in product.versions:
            payload.append(
                {
                    "product_id": product.product_id,
                    "sku": product.sku,
                    "name": product.name,
                    "category": version.category,
                    "base_price": version.base_price,
                    "valid_from": version.valid_from.isoformat(),
                }
            )
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=0), encoding="utf-8")


def _generate_orders_and_payments(
    config: GenerateConfig,
    rng: random.Random,
    customers: list[Customer],
    products: list[Product],
    stores: list[dict[str, Any]],
    start: date,
    end: date,
) -> dict[str, Any]:
    months = _month_range(start, end)
    per_month = config.order_lines // len(months)
    remainder = config.order_lines - per_month * len(months)

    files: list[str] = []
    missing_customer_orders: list[str] = []
    negative_lines: list[str] = []
    outlier_lines: list[str] = []
    decimal_comma_rows = 0
    mixed_date_rows = 0
    order_seq = 0
    line_seq = 0
    line_total = 0
    payment_rows = 0

    customer_ids = [c.customer_id for c in customers]
    {p.product_id: p for p in products}
    payments_path = config.incoming_dir / "payments.csv"

    with payments_path.open("w", encoding="utf-8", newline="") as pay_handle:
        pay_writer = csv.writer(pay_handle)
        pay_writer.writerow(
            [
                "payment_id",
                "order_id",
                "payment_date",
                "payment_method",
                "amount",
                "currency",
                "status",
            ]
        )

        for month_index, month in enumerate(months):
            target = per_month + (remainder if month_index == len(months) - 1 else 0)
            if target == 0:
                continue
            month_end = min(_next_month(month) - timedelta(days=1), end)
            if month_end < month:
                continue
            path = config.incoming_dir / f"orders_{month.strftime('%Y-%m')}.csv"
            files.append(path.name)
            lines_written = 0
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(
                    [
                        "order_id",
                        "line_number",
                        "order_date",
                        "customer_id",
                        "product_id",
                        "store_id",
                        "quantity",
                        "unit_price",
                        "discount_pct",
                        "currency",
                        "channel",
                    ]
                )
                while lines_written < target:
                    order_seq += 1
                    order_id = f"ORD{order_seq:09d}"
                    span = (month_end - month).days
                    order_date = month + timedelta(days=rng.randint(0, max(0, span)))
                    store_id = rng.choice(stores)["store_id"]
                    currency = "USD" if rng.random() < 0.1 else "ARS"
                    channel = rng.choice(CHANNELS)
                    is_missing_customer = order_seq % 100 == 0 or rng.random() < 0.003
                    if is_missing_customer:
                        customer_id = f"CUST9{rng.randint(10000, 99999):05d}"
                        missing_customer_orders.append(order_id)
                    else:
                        customer_id = rng.choice(customer_ids)

                    n_lines = min(rng.choices([1, 2, 3, 4, 5], weights=[45, 30, 15, 7, 3])[0], target - lines_written)
                    if n_lines <= 0:
                        n_lines = 1

                    total = 0.0
                    date_text = _fmt_date(order_date, rng)
                    if "/" in date_text:
                        mixed_date_rows += 1

                    for line_number in range(1, n_lines + 1):
                        line_seq += 1
                        product = rng.choice(products)
                        price_ars, _cost, _category = product.price_at(order_date)
                        unit_price = _order_unit_price(price_ars, currency, rng.uniform(0.95, 1.05))
                        quantity = rng.choices([1, 2, 3, 4, 5, 6, 10], weights=[50, 22, 12, 6, 4, 3, 3])[0]
                        if line_seq % 250 == 0 or rng.random() < 0.002:
                            quantity = -quantity
                            negative_lines.append(f"{order_id}:{line_number}")
                        if line_seq % 211 == 0 or rng.random() < 0.003:
                            unit_price = _order_unit_price(
                                price_ars, currency, rng.choice([50.0, 80.0, 0.001])
                            )
                            outlier_lines.append(f"{order_id}:{line_number}")
                        discount = rng.choice([0, 0, 0, 5, 10, 15, 20, 25])

                        comma_prob = 0.15
                        price_text = _money(unit_price, rng, comma_prob)
                        if "," in price_text:
                            decimal_comma_rows += 1
                        writer.writerow(
                            [
                                order_id,
                                line_number,
                                date_text,
                                customer_id,
                                product.product_id,
                                store_id,
                                quantity,
                                price_text,
                                discount,
                                currency,
                                channel,
                            ]
                        )
                        lines_written += 1
                        line_total += 1
                        total += quantity * unit_price * (1 - discount / 100)

                    total = max(total, 0.0)
                    split = rng.random() < 0.2 and total > 0
                    shares = [0.6, 0.4] if split else [1.0]
                    for share_index, share in enumerate(shares, start=1):
                        payment_id = f"PAY{order_seq:09d}{share_index}"
                        amount = round(total * share, 2)
                        amount_text = _money(amount, rng, 0.15)
                        if "," in amount_text:
                            decimal_comma_rows += 1
                        pay_writer.writerow(
                            [
                                payment_id,
                                order_id,
                                _fmt_date(order_date, rng),
                                rng.choice(PAYMENT_METHODS),
                                amount_text,
                                currency,
                                rng.choices(["approved", "pending", "rejected"], weights=[90, 7, 3])[0],
                            ]
                        )
                        payment_rows += 1

    # A resent duplicate file: same rows, different batch identity.
    duplicate_source = config.incoming_dir / files[len(files) // 2]
    duplicate_name = duplicate_source.stem + "_resend" + duplicate_source.suffix
    shutil.copyfile(duplicate_source, config.incoming_dir / duplicate_name)
    files.append(duplicate_name)

    return {
        "files": files,
        "missing_customer_orders": missing_customer_orders,
        "negative_lines": negative_lines,
        "outlier_lines": outlier_lines,
        "decimal_comma_rows": decimal_comma_rows,
        "mixed_date_rows": mixed_date_rows,
        "line_total": line_total,
        "payment_rows": payment_rows,
        "order_seq": order_seq,
    }


def _clear_generated_files(config: GenerateConfig) -> None:
    """Remove files generated by a previous run so runs never mix datasets."""
    for pattern in ("orders_*.csv", "customers.csv", "products.csv", "payments.csv"):
        for path in config.incoming_dir.glob(pattern):
            path.unlink()

    for path in (
        config.erp_dir / "stores.csv",
        config.erp_dir / "inventory_snapshot.csv",
        config.api_dir / "product_catalog.json",
    ):
        path.unlink(missing_ok=True)


def generate(config: GenerateConfig) -> Manifest:
    """Generate the dataset and write ``manifest.json`` next to it."""
    config.ensure_dirs()
    _clear_generated_files(config)
    rng = random.Random(config.seed)
    fake = Faker("es_AR")
    Faker.seed(config.seed)

    start = _add_months(config.end_date, -(config.months - 1))
    end = config.end_date

    stores = _build_stores(rng)[: config.stores]
    products, changed_products = _build_products(rng, fake, config.products, start, end)
    customers, customer_defects = _build_customers(rng, fake, config.customers, start, end)

    customer_rows = _write_customers(config.incoming_dir / "customers.csv", customers, start, rng)
    product_rows = _write_products(config.incoming_dir / "products.csv", products)
    _write_stores(config.erp_dir / "stores.csv", stores)
    inventory_rows = _write_inventory(
        config.erp_dir / "inventory_snapshot.csv", rng, products, stores, config, end
    )
    _write_api_catalog(config.api_dir / "product_catalog.json", products)

    orders = _generate_orders_and_payments(
        config, rng, customers, products, stores, start, end
    )

    counts = {
        "customers_rows": customer_rows,
        "customers_distinct": len(customers),
        "products_rows": product_rows,
        "products_distinct": len(products),
        "stores": len(stores),
        "inventory_rows": inventory_rows,
        "order_lines": orders["line_total"],
        "orders": orders["order_seq"],
        "payments": orders["payment_rows"],
        "order_files": len([f for f in orders["files"] if "_resend" not in f]),
    }

    defects: dict[str, dict[str, Any]] = {
        "duplicate_customer_spelling": {
            "count": len(customer_defects["duplicated"]),
            "total_duplicate_rows": len(customer_defects["duplicated"]),
            "sample_ids": customer_defects["duplicated"][:100],
            "detection": "stg_files__customers normalizes name and dedups by CUIT/email; dq test",
        },
        "mixed_date_formats": {
            "count": orders["mixed_date_rows"],
            "detection": "FileDropExtractor parses ISO and DD/MM/YYYY; profiling records formats",
        },
        "decimal_comma": {
            "count": orders["decimal_comma_rows"],
            "detection": "FileDropExtractor normalizes decimal comma; profiling pattern",
        },
        "product_category_change": {
            "count": len(changed_products),
            "sample_ids": changed_products[:100],
            "detection": "core.dim_product SCD2 creates a new version per category change",
        },
        "missing_customer_order": {
            "count": len(orders["missing_customer_orders"]),
            "sample_ids": orders["missing_customer_orders"][:100],
            "detection": "fact_sales resolves inferred member -1; meta.rejected_rows LATE_ARRIVING_DIMENSION",
        },
        "duplicate_file": {
            "count": 1,
            "sample_ids": [f for f in orders["files"] if "_resend" in f],
            "detection": "raw unique (_source, _row_hash) makes resend idempotent",
        },
        "invalid_cuit": {
            "count": len(customer_defects["invalid_cuits"]),
            "sample_ids": customer_defects["invalid_cuits"][:100],
            "detection": "stg_files__customers cuit validation flag; dq test",
        },
        "negative_quantity": {
            "count": len(orders["negative_lines"]),
            "sample_ids": orders["negative_lines"][:100],
            "detection": "stg_files__orders flags negative quantity; dq test on fact_sales",
        },
        "price_outlier": {
            "count": len(orders["outlier_lines"]),
            "sample_ids": orders["outlier_lines"][:100],
            "detection": "stg_files__orders z-score outlier flag; dq test",
        },
    }

    manifest = Manifest(
        config=config,
        counts=counts,
        defects=defects,
        files={
            "orders": orders["files"],
            "customers": ["customers.csv"],
            "products": ["products.csv"],
            "payments": ["payments.csv"],
            "erp": ["erp/stores.csv", "erp/inventory_snapshot.csv"],
            "api": ["api/product_catalog.json"],
        },
    )
    manifest_path = config.out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
