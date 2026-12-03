"""Tests for the paginated REST extractor against the bundled mock API."""

from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from ingestion.contracts.loader import load_contracts
from ingestion.extractors.rest import RestApiExtractor
from ops.mockapi import server as mock

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


def _catalog(rows: int) -> list[dict[str, object]]:
    return [
        {
            "product_id": f"PROD{i:04d}",
            "sku": f"SKU-{i:05d}",
            "name": f"Producto {i}",
            "category": "Bebidas",
            "base_price": 100.0 + i,
            "valid_from": "2024-01-01",
        }
        for i in range(1, rows + 1)
    ]


def test_rest_extractor_paginates_and_normalizes() -> None:
    mock._CATALOG = _catalog(250)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), mock.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        port = httpd.server_address[1]
        contracts = load_contracts(CONTRACTS_DIR)
        extractor = RestApiExtractor(
            f"http://127.0.0.1:{port}",
            "product_catalog",
            contracts["api.product_catalog"],
            token="demo-token",
            page_size=100,
        )
        batches = list(extractor.extract())
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert len(batches) == 3
    assert sum(len(batch.rows) for batch in batches) == 250
    assert batches[0].metadata["next_page"] == 2
    assert batches[-1].metadata["next_page"] is None
    assert batches[0].rows[0]["base_price"] in {"101", "101.0"}
    assert batches[0].rows[0]["valid_from"] == "2024-01-01"
