"""Tests for contract loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from ingestion.contracts.loader import ContractError, load_contracts

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


def test_repository_contracts_load() -> None:
    contracts = load_contracts(CONTRACTS_DIR)
    expected = {
        "files.customers",
        "files.products",
        "files.orders",
        "files.payments",
        "erp.stores",
        "erp.inventory_snapshot",
        "api.product_catalog",
    }
    assert expected.issubset(contracts)
    assert contracts["files.orders"].primary_key == ["order_id", "line_number"]
    assert contracts["files.orders"].watermark == "order_date"


def test_invalid_contract_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "bad.yml").write_text(
        "source: files.bad\nentity: bad\ncolumns: [{name: x, type: nope}]\n", encoding="utf-8"
    )
    with pytest.raises(ContractError):
        load_contracts(tmp_path)


def test_duplicate_column_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "bad.yml").write_text(
        "source: files.bad\nentity: bad\ncolumns:\n"
        "  - {name: x, type: string}\n  - {name: x, type: string}\n",
        encoding="utf-8",
    )
    with pytest.raises(ContractError):
        load_contracts(tmp_path)


def test_missing_directory_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        load_contracts(tmp_path / "nope")
