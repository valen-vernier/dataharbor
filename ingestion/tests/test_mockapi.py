"""Tests for the bundled mock API catalog loading behavior."""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from ops.mockapi import server as mock


def _row(product_id: str) -> dict[str, object]:
    return {
        "product_id": product_id,
        "sku": f"SKU-{product_id}",
        "name": f"Producto {product_id}",
        "category": "Bebidas",
        "base_price": 100.0,
        "valid_from": "2024-01-01",
    }


def _get(port: int, path: str) -> dict[str, object]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}") as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_mockapi_loads_and_refreshes_catalog_without_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = tmp_path / "product_catalog.json"
    monkeypatch.setattr(mock, "_CATALOG_PATH", catalog)
    monkeypatch.setattr(mock, "_CATALOG", [])
    monkeypatch.setattr(mock, "_CATALOG_MTIME_NS", None)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), mock.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        assert _get(port, "/health")["rows"] == 0

        catalog.write_text(json.dumps([_row("PROD1")]), encoding="utf-8")
        assert _get(port, "/health")["rows"] == 1

        mtime_ns = mock._CATALOG_MTIME_NS
        assert mtime_ns is not None
        catalog.write_text(
            json.dumps([_row("PROD1"), _row("PROD2")]), encoding="utf-8"
        )
        os.utime(catalog, ns=(mtime_ns, mtime_ns + 1_000_000))
        assert _get(port, "/health")["rows"] == 2
    finally:
        httpd.shutdown()
        httpd.server_close()
