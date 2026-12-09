"""Independent expected results for the business marts.

The calculations in this module use the generated source files directly. They do
not read the warehouse or dbt models, so the mart tests are not snapshots of the
implementation they are meant to verify.
"""

from __future__ import annotations

import csv
import json
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

CENT = Decimal("0.01")
TEN_THOUSANDTH = Decimal("0.0001")
MONTH_NAMES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}


@dataclass(frozen=True)
class OrderLine:
    order_id: str
    line_number: int
    order_date: date
    customer_id: str
    product_id: str
    store_id: str
    quantity: int
    unit_price: Decimal
    discount_pct: Decimal
    currency_code: str


@dataclass(frozen=True)
class Version:
    key: str
    valid_from: date
    valid_to: date | None
    is_current: bool
    name: str = ""
    sku: str = ""
    category: str = ""
    base_price: Decimal = Decimal("0")
    cost_price: Decimal | None = None


@dataclass(frozen=True)
class FactLine:
    order_id: str
    order_date: date
    customer_id: str
    product_id: str
    store_id: str
    quantity: int
    gross_amount: Decimal
    net_amount: Decimal
    gross_amount_ars: Decimal
    cost_amount: Decimal
    margin_amount: Decimal
    fx_rate_to_ars: Decimal
    amount_ars: Decimal
    amount_usd: Decimal | None
    currency_code: str
    customer_version: Version | None
    product_version: Version | None


def _round2(value: Decimal) -> Decimal:
    result = value.quantize(CENT, rounding=ROUND_HALF_UP)
    return Decimal("0.00") if result == 0 else result


def _round4(value: Decimal) -> Decimal:
    result = value.quantize(TEN_THOUSANDTH, rounding=ROUND_HALF_UP)
    return Decimal("0.0000") if result == 0 else result


def _decimal(value: str | None) -> Decimal:
    if value is None or not value.strip():
        return Decimal("0")
    return Decimal(value.strip().replace(",", "."))


def _parse_date(value: str) -> date:
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unsupported date: {value!r}")


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _version_at(versions: list[Version], value: date) -> Version | None:
    if not versions:
        return None
    starts = [version.valid_from for version in versions]
    index = bisect_right(starts, value) - 1
    if index < 0:
        return None
    version = versions[index]
    if version.valid_to is not None and value > version.valid_to:
        return None
    return version


def _load_orders(root: Path) -> list[OrderLine]:
    deduped: dict[tuple[str, int], OrderLine] = {}
    for path in sorted((root / "data" / "incoming").glob("orders_*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                order_id = row["order_id"].strip()
                line_number = int(row["line_number"])
                deduped[(order_id, line_number)] = OrderLine(
                    order_id=order_id,
                    line_number=line_number,
                    order_date=_parse_date(row["order_date"]),
                    customer_id=row["customer_id"].strip(),
                    product_id=row["product_id"].strip(),
                    store_id=row["store_id"].strip(),
                    quantity=int(row["quantity"]),
                    unit_price=_decimal(row["unit_price"]),
                    discount_pct=_decimal(row["discount_pct"]),
                    currency_code=row["currency"].strip().upper(),
                )
    return list(deduped.values())


def _load_products(root: Path) -> dict[str, list[Version]]:
    raw: dict[tuple[str, date], Version] = {}
    catalog = json.loads((root / "data" / "api" / "product_catalog.json").read_text(encoding="utf-8"))
    for row in catalog:
        valid_from = _parse_date(row["valid_from"])
        raw[(row["product_id"], valid_from)] = Version(
            key=row["product_id"],
            valid_from=valid_from,
            valid_to=None,
            is_current=False,
            name=row["name"],
            sku=row["sku"],
            category=row["category"],
            base_price=_decimal(str(row["base_price"])),
            cost_price=None,
        )

    with (root / "data" / "incoming" / "products.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        for row in csv.DictReader(handle):
            valid_from = _parse_date(row["updated_at"])
            raw[(row["product_id"], valid_from)] = Version(
                key=row["product_id"],
                valid_from=valid_from,
                valid_to=None,
                is_current=False,
                name=row["name"],
                sku=row["sku"],
                category=row["category"],
                base_price=_decimal(row["base_price"]),
                cost_price=_decimal(row["cost_price"]),
            )

    grouped: dict[str, list[Version]] = defaultdict(list)
    for (product_id, _), version in raw.items():
        grouped[product_id].append(version)

    result: dict[str, list[Version]] = {}
    for product_id, versions in grouped.items():
        ordered = sorted(versions, key=lambda item: item.valid_from)
        result[product_id] = [
            Version(
                key=version.key,
                valid_from=version.valid_from,
                valid_to=(
                    ordered[index + 1].valid_from - timedelta(days=1)
                    if index + 1 < len(ordered)
                    else None
                ),
                is_current=index == len(ordered) - 1,
                name=version.name,
                sku=version.sku,
                category=version.category,
                base_price=version.base_price,
                cost_price=version.cost_price,
            )
            for index, version in enumerate(ordered)
        ]
    return result


def _load_customers(root: Path) -> dict[str, list[Version]]:
    raw: dict[tuple[str, date], Version] = {}
    with (root / "data" / "incoming" / "customers.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        for row in csv.DictReader(handle):
            valid_from = _parse_date(row["updated_at"])
            raw[(row["customer_id"], valid_from)] = Version(
                key=row["customer_id"],
                valid_from=valid_from,
                valid_to=None,
                is_current=False,
            )

    grouped: dict[str, list[Version]] = defaultdict(list)
    for (customer_id, _), version in raw.items():
        grouped[customer_id].append(version)

    result: dict[str, list[Version]] = {}
    for customer_id, versions in grouped.items():
        ordered = sorted(versions, key=lambda item: item.valid_from)
        result[customer_id] = [
            Version(
                key=version.key,
                valid_from=version.valid_from,
                valid_to=(
                    ordered[index + 1].valid_from - timedelta(days=1)
                    if index + 1 < len(ordered)
                    else None
                ),
                is_current=index == len(ordered) - 1,
            )
            for index, version in enumerate(ordered)
        ]
    return result


def _load_stores(root: Path) -> set[str]:
    with (root / "data" / "erp" / "stores.csv").open(encoding="utf-8-sig", newline="") as handle:
        return {row["store_id"].strip() for row in csv.DictReader(handle)}


def _load_store_metadata(root: Path) -> dict[str, dict[str, str]]:
    with (root / "data" / "erp" / "stores.csv").open(encoding="utf-8-sig", newline="") as handle:
        return {
            row["store_id"].strip(): {
                "store_name": row["name"].strip().title(),
                "city": row["city"].strip().title(),
                "province": row["province"].strip().title(),
            }
            for row in csv.DictReader(handle)
        }


def _load_inventory(root: Path) -> dict[tuple[str, str], dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    with (root / "data" / "erp" / "inventory_snapshot.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        for row in csv.DictReader(handle):
            key = (row["product_id"].strip(), row["store_id"].strip())
            snapshot_date = _parse_date(row["snapshot_date"])
            current = latest.get(key)
            if current is not None and snapshot_date <= current["snapshot_date"]:
                continue
            latest[key] = {
                "snapshot_date": snapshot_date,
                "product_id": key[0],
                "store_id": key[1],
                "quantity_on_hand": int(row["quantity_on_hand"]),
                "unit_cost": _decimal(row["unit_cost"]),
            }
    return latest


def _load_fx(root: Path) -> dict[str, list[tuple[date, Decimal]]]:
    grouped: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    with (root / "dbt" / "seeds" / "exchange_rates.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        for row in csv.DictReader(handle):
            grouped[row["currency_code"]].append(
                (_parse_date(row["date"]), _decimal(row["rate_to_ars"]))
            )
    for rows in grouped.values():
        rows.sort(key=lambda item: item[0])
    return grouped


def _rate_at(rates: dict[str, list[tuple[date, Decimal]]], currency: str, value: date) -> Decimal | None:
    if currency == "ARS":
        return Decimal("1")
    rows = rates.get(currency, [])
    dates = [row[0] for row in rows]
    index = bisect_right(dates, value) - 1
    if index < 0:
        return None
    return rows[index][1]


def _build_facts(root: Path) -> list[FactLine]:
    products = _load_products(root)
    customers = _load_customers(root)
    stores = _load_stores(root)
    rates = _load_fx(root)
    facts: list[FactLine] = []

    for order in _load_orders(root):
        customer_version = _version_at(customers.get(order.customer_id, []), order.order_date)
        product_version = _version_at(products.get(order.product_id, []), order.order_date)
        fx_rate = _rate_at(rates, order.currency_code, order.order_date)
        usd_rate = _rate_at(rates, "USD", order.order_date)
        gross = _round2(Decimal(order.quantity) * order.unit_price)
        net = _round2(
            Decimal(order.quantity) * order.unit_price * (1 - order.discount_pct / 100)
        )
        cost_price = (
            product_version.cost_price
            if product_version is not None and product_version.cost_price is not None
            else Decimal("0")
        )
        cost = _round2(Decimal(order.quantity) * cost_price)
        effective_fx = fx_rate if fx_rate is not None else Decimal("1")
        gross_ars = _round2(gross * effective_fx)
        amount_ars = _round2(net * effective_fx)
        margin = _round2(amount_ars - cost)
        amount_usd = (
            _round2(amount_ars / usd_rate)
            if usd_rate is not None and usd_rate != 0
            else None
        )
        facts.append(
            FactLine(
                order_id=order.order_id,
                order_date=order.order_date,
                customer_id=order.customer_id,
                product_id=order.product_id,
                store_id=order.store_id if order.store_id in stores else "UNKNOWN",
                quantity=order.quantity,
                gross_amount=gross,
                net_amount=net,
                gross_amount_ars=gross_ars,
                cost_amount=cost,
                margin_amount=margin,
                fx_rate_to_ars=effective_fx,
                amount_ars=amount_ars,
                amount_usd=amount_usd,
                currency_code=order.currency_code,
                customer_version=customer_version,
                product_version=product_version,
            )
        )
    return facts


def _sum(values: Iterable[Decimal | None]) -> Decimal | None:
    present = [value for value in values if value is not None]
    return sum(present, Decimal("0")) if present else None


def _ratio(numerator: Decimal, denominator: Decimal, places: Decimal) -> Decimal | None:
    if not denominator:
        return None
    result = (numerator / denominator).quantize(places, rounding=ROUND_HALF_UP)
    return result.copy_abs() if result == 0 else result


def _daily(facts: list[FactLine]) -> list[dict[str, Any]]:
    groups: dict[tuple[date, str], list[FactLine]] = defaultdict(list)
    for fact in facts:
        groups[(fact.order_date, fact.store_id)].append(fact)

    rows: list[dict[str, Any]] = []
    for (order_date, store_id), lines in sorted(groups.items()):
        revenue = _round2(sum((line.amount_ars for line in lines), Decimal("0")))
        margin = _round2(sum((line.margin_amount for line in lines), Decimal("0")))
        rows.append(
            {
                "order_date": order_date.isoformat(),
                "date_sk": int(order_date.strftime("%Y%m%d")),
                "store_id": store_id,
                "order_count": len({line.order_id for line in lines}),
                "order_line_count": len(lines),
                "units": sum(line.quantity for line in lines),
                "gross_revenue": _round2(
                    sum(
                        (line.gross_amount * line.fx_rate_to_ars for line in lines),
                        Decimal("0"),
                    )
                ),
                "revenue": revenue,
                "margin": margin,
                "margin_pct": _ratio(margin, revenue, TEN_THOUSANDTH),
                "revenue_ars": _round2(sum((line.amount_ars for line in lines), Decimal("0"))),
                "revenue_usd": _sum(line.amount_usd for line in lines),
            }
        )
    return rows


def _monthly(facts: list[FactLine]) -> list[dict[str, Any]]:
    groups: dict[tuple[date, str], list[FactLine]] = defaultdict(list)
    for fact in facts:
        groups[(_month_start(fact.order_date), fact.store_id)].append(fact)

    rows: list[dict[str, Any]] = []
    for (month_start, store_id), lines in sorted(groups.items()):
        revenue = _round2(sum((line.amount_ars for line in lines), Decimal("0")))
        margin = _round2(sum((line.margin_amount for line in lines), Decimal("0")))
        order_count = len({line.order_id for line in lines})
        rows.append(
            {
                "month_start": month_start.isoformat(),
                "month_yyyymm": month_start.strftime("%Y-%m"),
                "year": month_start.year,
                "month": month_start.month,
                "month_name": MONTH_NAMES[month_start.month],
                "month_sort": month_start.year * 100 + month_start.month,
                "store_id": store_id,
                "order_count": order_count,
                "units": sum(line.quantity for line in lines),
                "revenue": revenue,
                "margin": margin,
                "margin_pct": _ratio(margin, revenue, TEN_THOUSANDTH),
                "avg_ticket": _ratio(revenue, Decimal(order_count), CENT),
                "revenue_ars": _round2(sum((line.amount_ars for line in lines), Decimal("0"))),
                "revenue_usd": _sum(line.amount_usd for line in lines),
            }
        )
    return rows


def _currency(facts: list[FactLine]) -> list[dict[str, Any]]:
    groups: dict[date, list[FactLine]] = defaultdict(list)
    for fact in facts:
        groups[_month_start(fact.order_date)].append(fact)

    rows: list[dict[str, Any]] = []
    for month_start, lines in sorted(groups.items()):
        revenue_ars_denominated = _round2(
            sum((line.amount_ars for line in lines if line.currency_code == "ARS"), Decimal("0"))
        )
        revenue_usd_denominated_ars = _round2(
            sum((line.amount_ars for line in lines if line.currency_code == "USD"), Decimal("0"))
        )
        revenue_ars = _round2(sum((line.amount_ars for line in lines), Decimal("0")))
        revenue_usd = _sum(line.amount_usd for line in lines)
        rows.append(
            {
                "month_yyyymm": month_start.strftime("%Y-%m"),
                "year": month_start.year,
                "month": month_start.month,
                "month_name": MONTH_NAMES[month_start.month],
                "order_count": len({line.order_id for line in lines}),
                "revenue_ars_denominated": revenue_ars_denominated,
                "revenue_usd_denominated_ars": revenue_usd_denominated_ars,
                "revenue_ars": revenue_ars,
                "revenue_usd": _round2(revenue_usd) if revenue_usd is not None else None,
                "usd_share": _ratio(revenue_usd_denominated_ars, revenue_ars, TEN_THOUSANDTH),
            }
        )
    return rows


def _inventory(
    root: Path, products: dict[str, list[Version]]
) -> list[dict[str, Any]]:
    current_products = {
        product_id: versions[-1]
        for product_id, versions in products.items()
        if versions
    }
    stores = _load_store_metadata(root)
    rows: list[dict[str, Any]] = []

    for snapshot in sorted(
        _load_inventory(root).values(),
        key=lambda row: (str(row["product_id"]), str(row["store_id"])),
    ):
        product = current_products.get(str(snapshot["product_id"]))
        store = stores.get(str(snapshot["store_id"]))
        if product is None or store is None:
            continue
        quantity = int(snapshot["quantity_on_hand"])
        unit_cost = snapshot["unit_cost"]
        rows.append(
            {
                "snapshot_date": snapshot["snapshot_date"].isoformat(),
                "product_id": snapshot["product_id"],
                "sku": product.sku,
                "product_name": product.name.title(),
                "category": product.category.title(),
                "store_id": snapshot["store_id"],
                "store_name": store["store_name"],
                "city": store["city"],
                "province": store["province"],
                "quantity_on_hand": quantity,
                "unit_cost": unit_cost,
                "inventory_value": _round2(Decimal(quantity) * unit_cost),
                "is_out_of_stock": quantity <= 0,
                "needs_reorder": quantity <= 0,
            }
        )
    return rows


def _margin(facts: list[FactLine], products: dict[str, list[Version]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, date], list[FactLine]] = defaultdict(list)
    for fact in facts:
        if fact.product_version is not None:
            groups[(fact.product_id, _month_start(fact.order_date))].append(fact)

    rows: list[dict[str, Any]] = []
    for (product_id, month_start), lines in sorted(groups.items()):
        revenue = _round2(sum((line.amount_ars for line in lines), Decimal("0")))
        cost = _round2(sum((line.cost_amount for line in lines), Decimal("0")))
        margin = _round2(sum((line.margin_amount for line in lines), Decimal("0")))
        units = sum(line.quantity for line in lines)
        current = products[product_id][-1]
        rows.append(
            {
                "product_id": product_id,
                "product_name": current.name,
                "category": current.category,
                "month_yyyymm": month_start.strftime("%Y-%m"),
                "year": month_start.year,
                "month": month_start.month,
                "month_name": MONTH_NAMES[month_start.month],
                "order_count": len({line.order_id for line in lines}),
                "units": units,
                "revenue": revenue,
                "cost": cost,
                "margin": margin,
                "margin_pct": _ratio(margin, revenue, TEN_THOUSANDTH),
                "avg_unit_cost": _ratio(cost, Decimal(units), CENT),
            }
        )
    return rows


def _abc(facts: list[FactLine], products: dict[str, list[Version]]) -> list[dict[str, Any]]:
    groups: dict[str, list[FactLine]] = defaultdict(list)
    for fact in facts:
        if fact.product_version is not None:
            groups[fact.product_id].append(fact)

    products_totals: list[dict[str, Any]] = [
        {
            "product_id": product_id,
            "order_count": len({line.order_id for line in lines}),
            "units": sum(line.quantity for line in lines),
            "revenue": _round2(sum((line.amount_ars for line in lines), Decimal("0"))),
        }
        for product_id, lines in groups.items()
    ]
    total_revenue = sum((row["revenue"] for row in products_totals), Decimal("0"))
    ordered = sorted(products_totals, key=lambda row: (-row["revenue"], row["product_id"]))
    rows: list[dict[str, Any]] = []
    cumulative = Decimal("0")
    for index, row in enumerate(ordered, start=1):
        revenue = row["revenue"]
        cumulative += revenue
        preceding = cumulative - revenue
        current = products[row["product_id"]][-1]
        preceding_share = preceding / total_revenue if total_revenue else Decimal("0")
        cumulative_share = _ratio(cumulative, total_revenue, TEN_THOUSANDTH)
        if cumulative_share is not None:
            cumulative_share = max(Decimal("0"), min(cumulative_share, Decimal("1")))
        rows.append(
            {
                "product_id": row["product_id"],
                "product_name": current.name,
                "category": current.category,
                "revenue": revenue,
                "units": row["units"],
                "order_count": row["order_count"],
                "revenue_rank": index,
                "total_revenue": total_revenue,
                "revenue_share": _ratio(revenue, total_revenue, TEN_THOUSANDTH),
                "cumulative_share": cumulative_share,
                "abc_class": (
                    "A" if preceding_share < Decimal("0.80") else "B" if preceding_share < Decimal("0.95") else "C"
                ),
            }
        )
    return rows


def _ntile(rows: list[dict[str, Any]], sort_key, score_key: str) -> None:
    ordered = sorted(rows, key=sort_key)
    size, remainder = divmod(len(ordered), 5)
    index = 0
    for bucket in range(1, 6):
        count = size + (1 if bucket <= remainder else 0)
        for row in ordered[index : index + count]:
            row[score_key] = bucket
        index += count


def _rfm(facts: list[FactLine]) -> list[dict[str, Any]]:
    reference_date = max(fact.order_date for fact in facts)
    groups: dict[str, list[FactLine]] = defaultdict(list)
    for fact in facts:
        if fact.customer_version is not None and fact.customer_version.is_current:
            groups[fact.customer_id].append(fact)

    rows: list[dict[str, Any]] = []
    for customer_id, lines in groups.items():
        last_order_date = max(line.order_date for line in lines)
        rows.append(
            {
                "customer_id": customer_id,
                "reference_date": reference_date.isoformat(),
                "last_order_date": last_order_date.isoformat(),
                "recency_days": (reference_date - last_order_date).days,
                "frequency": len({line.order_id for line in lines}),
                "monetary": _round2(sum((line.amount_ars for line in lines), Decimal("0"))),
            }
        )

    _ntile(rows, lambda row: (-int(row["recency_days"]), str(row["customer_id"])), "recency_score")
    _ntile(rows, lambda row: (int(row["frequency"]), str(row["customer_id"])), "frequency_score")
    _ntile(rows, lambda row: (row["monetary"], str(row["customer_id"])), "monetary_score")

    for row in rows:
        recency = int(row["recency_score"])
        frequency = int(row["frequency_score"])
        monetary = int(row["monetary_score"])
        row["rfm_cell"] = f"{recency}{frequency}{monetary}"
        row["rfm_total"] = recency + frequency + monetary
        if recency >= 4 and frequency >= 4 and monetary >= 4:
            row["segment_label"] = "Campeones"
        elif recency >= 3 and frequency >= 3:
            row["segment_label"] = "Leales"
        elif recency >= 4 and frequency <= 2:
            row["segment_label"] = "Recién llegados"
        elif recency == 3 and frequency <= 2:
            row["segment_label"] = "Prometedores"
        elif recency <= 2 and frequency >= 3 and monetary >= 3:
            row["segment_label"] = "En riesgo"
        elif recency <= 2 and frequency >= 2:
            row["segment_label"] = "Necesitan atención"
        elif recency <= 2 and frequency <= 1:
            row["segment_label"] = "Perdidos"
        else:
            row["segment_label"] = "Otros"
    return sorted(rows, key=lambda row: str(row["customer_id"]))


def _cohort(facts: list[FactLine]) -> list[dict[str, Any]]:
    activity: set[tuple[str, date]] = {
        (fact.customer_id, _month_start(fact.order_date))
        for fact in facts
        if fact.customer_version is not None
    }
    cohorts: dict[str, date] = {}
    for customer_id, month in activity:
        if customer_id not in cohorts or month < cohorts[customer_id]:
            cohorts[customer_id] = month

    cohort_sizes: dict[date, int] = defaultdict(int)
    for cohort_month in cohorts.values():
        cohort_sizes[cohort_month] += 1

    retained: dict[tuple[date, int], set[str]] = defaultdict(set)
    for customer_id, month in activity:
        cohort_month = cohorts[customer_id]
        offset = (month.year - cohort_month.year) * 12 + month.month - cohort_month.month
        if 0 <= offset <= 12:
            retained[(cohort_month, offset)].add(customer_id)

    rows: list[dict[str, Any]] = []
    for cohort_month, size in sorted(cohort_sizes.items()):
        for offset in range(13):
            retained_customers = len(retained.get((cohort_month, offset), set()))
            rows.append(
                {
                    "cohort_month": cohort_month.isoformat(),
                    "cohort_size": size,
                    "month_offset": offset,
                    "retained_customers": retained_customers,
                    "retention_pct": _ratio(
                        Decimal(retained_customers), Decimal(size), TEN_THOUSANDTH
                    ),
                }
            )
    return rows


def expected_marts(root: Path) -> dict[str, list[dict[str, Any]]]:
    """Return independently calculated rows for the eight key business marts."""
    facts = _build_facts(root)
    products = _load_products(root)
    return {
        "mart_sales_daily": _daily(facts),
        "mart_sales_monthly": _monthly(facts),
        "mart_sales_currency": _currency(facts),
        "mart_product_margin": _margin(facts, products),
        "mart_product_abc": _abc(facts, products),
        "mart_customer_rfm": _rfm(facts),
        "mart_cohort_retention": _cohort(facts),
        "mart_inventory": _inventory(root, products),
    }


def golden_snapshot(root: Path) -> dict[str, Any]:
    """Return the golden snapshot calculated only from the generated source files."""
    facts = _build_facts(root)
    monthly_totals: dict[str, dict[str, Any]] = {}
    for row in _monthly(facts):
        month = str(row["month_yyyymm"])
        aggregate = monthly_totals.setdefault(
            month,
            {
                "month": month,
                "revenue": Decimal("0"),
                "revenue_ars": Decimal("0"),
                "order_count": 0,
            },
        )
        aggregate["revenue"] += row["revenue"]
        aggregate["revenue_ars"] += row["revenue_ars"]
        aggregate["order_count"] += row["order_count"]

    return {
        "fact_sales": {
            "rows": len(facts),
            "revenue_ars": str(
                _round2(sum((fact.amount_ars for fact in facts), Decimal("0")))
            ),
            "revenue_usd": str(
                _round2(sum((fact.amount_usd or Decimal("0") for fact in facts), Decimal("0")))
            ),
        },
        "mart_sales_monthly": [
            {
                "month": aggregate["month"],
                "revenue": str(_round2(aggregate["revenue"])),
                "revenue_ars": str(_round2(aggregate["revenue_ars"])),
                "order_count": aggregate["order_count"],
            }
            for _, aggregate in sorted(monthly_totals.items())
        ],
    }
