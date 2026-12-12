"""Unit tests for the smoke summary module."""

from __future__ import annotations

from ingestion import smoke


def test_smoke_registry_contains_required_tables() -> None:
    registered = {
        (layer, table) for layer, tables in smoke.LAYER_TABLES.items() for table in tables
    }
    assert set(smoke.REQUIRED_NON_EMPTY) <= registered


def test_sanitize_url_hides_credentials() -> None:
    cleaned = smoke.sanitize_url("postgresql://user:secret@db:5432/dataharbor")
    assert cleaned == "postgresql://db:5432/dataharbor"
    assert "secret" not in cleaned
