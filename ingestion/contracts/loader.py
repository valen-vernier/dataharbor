"""Load and validate YAML data contracts from a directory."""

from __future__ import annotations

from pathlib import Path

import yaml

from ingestion.contracts.schema import SourceContract


class ContractError(ValueError):
    """Raised when a contract file is invalid or a batch violates its contract."""


def load_contracts(directory: Path) -> dict[str, SourceContract]:
    """Load every ``*.yml``/``*.yaml`` contract keyed by ``source``."""
    if not directory.exists():
        raise ContractError(f"contracts directory not found: {directory}")

    contracts: dict[str, SourceContract] = {}
    for path in sorted(directory.glob("*.y*ml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        try:
            contract = SourceContract.model_validate(raw)
        except Exception as exc:
            raise ContractError(f"invalid contract {path.name}: {exc}") from exc
        if contract.source in contracts:
            raise ContractError(f"duplicate contract source {contract.source!r}")
        contracts[contract.source] = contract

    if not contracts:
        raise ContractError(f"no contracts found in {directory}")
    return contracts


def contract_for(contracts: dict[str, SourceContract], source: str) -> SourceContract:
    """Look up a contract by source name."""
    try:
        return contracts[source]
    except KeyError as exc:
        raise ContractError(f"no contract for source {source!r}") from exc
