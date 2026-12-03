"""Tests for pre-load profiling, drift detection and contract enforcement."""

from __future__ import annotations

from pathlib import Path

from ingestion.contracts.loader import load_contracts
from ingestion.models import Batch
from ingestion.profiling.profile import detect_drift, profile_batch, validate_contract

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


def _orders_batch(rows: list[dict[str, object]], columns: list[str]) -> Batch:
    return Batch(
        source="files.orders",
        entity="orders",
        batch_id="b1",
        rows=rows,
        columns=columns,
    )


def test_profile_infers_types_and_null_ratio() -> None:
    batch = _orders_batch(
        [
            {
                "order_id": "O1",
                "line_number": "1",
                "order_date": "2024-01-01",
                "quantity": "2",
                "unit_price": "10.5",
            },
            {
                "order_id": "O2",
                "line_number": "2",
                "order_date": "2024-01-02",
                "quantity": None,
                "unit_price": "12",
            },
        ],
        ["order_id", "line_number", "order_date", "quantity", "unit_price"],
    )
    profiles = profile_batch(batch)
    assert profiles["line_number"].inferred_type == "integer"
    assert profiles["unit_price"].inferred_type == "decimal"
    assert profiles["order_date"].inferred_type == "date"
    assert profiles["quantity"].null_ratio == 0.5
    assert profiles["order_id"].distinct_count == 2


def test_drift_detects_missing_required_column() -> None:
    contracts = load_contracts(CONTRACTS_DIR)
    contract = contracts["files.orders"]
    batch = _orders_batch([{"order_id": "O1"}], ["order_id"])
    profiles = profile_batch(batch)
    drifts = detect_drift(batch, contract, profiles, previous=None)
    missing = [drift for drift in drifts if drift.drift_type == "MISSING_COLUMN"]
    assert missing
    assert any(drift.severity == "error" for drift in missing)
    assert {drift.column_name for drift in missing} >= {"order_date", "quantity"}


def test_drift_detects_new_column_and_type_change() -> None:
    contracts = load_contracts(CONTRACTS_DIR)
    contract = contracts["files.orders"]
    batch = _orders_batch(
        [
            {
                "order_id": "O1",
                "line_number": "1",
                "order_date": "2024-01-01",
                "customer_id": "C1",
                "product_id": "P1",
                "store_id": "S1",
                "quantity": "1",
                "unit_price": "9.99",
                "discount_pct": "0",
                "currency": "ARS",
                "channel": "store",
                "surprise": "x",
            }
        ],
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
            "surprise",
        ],
    )
    profiles = profile_batch(batch)
    drifts = detect_drift(batch, contract, profiles, previous=None)
    assert any(drift.drift_type == "NEW_COLUMN" and drift.column_name == "surprise" for drift in drifts)

    previous = {"columns": {"quantity": {"inferred_type": "date"}}}
    drifts = detect_drift(batch, contract, profiles, previous=previous)
    assert any(drift.drift_type == "TYPE_CHANGED" and drift.column_name == "quantity" for drift in drifts)


def test_contract_null_ratio_violation() -> None:
    contracts = load_contracts(CONTRACTS_DIR)
    contract = contracts["files.customers"]
    batch = Batch(
        source="files.customers",
        entity="customers",
        batch_id="b1",
        rows=[
            {
                "customer_id": "C1",
                "name": None,
                "email": "a@b.com",
                "cuit": "20123456786",
                "segment": "VIP",
                "city": "CABA",
                "province": "CABA",
                "updated_at": "2024-01-01",
            }
        ],
    )
    profiles = profile_batch(batch)
    violations = validate_contract(batch, contract, profiles)
    assert any(
        violation.check == "max_null_ratio" and violation.severity == "error"
        for violation in violations
    )
