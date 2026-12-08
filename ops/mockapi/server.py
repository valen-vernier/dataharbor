"""Bundled mock REST API for the DataHarbor demo.

This is **not** an integration with any real third-party platform. It serves the
synthetic product catalog with cursor pagination so the REST extractor can be
exercised end to end.

Endpoints
---------
GET /health
GET /product_catalog?page=1&page_size=100&since=YYYY-MM-DD
    -> {"data": [...], "next_page": 2|null, "total": N}
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_CATALOG: list[dict[str, object]] = []
_CATALOG_PATH: Path | None = None
_CATALOG_MTIME_NS: int | None = None
_TOKEN = os.environ.get("DH_API_TOKEN", "demo-token")


def _load(path: Path) -> None:
    global _CATALOG, _CATALOG_PATH, _CATALOG_MTIME_NS
    _CATALOG = json.loads(path.read_text(encoding="utf-8"))
    _CATALOG_PATH = path
    _CATALOG_MTIME_NS = path.stat().st_mtime_ns


def _refresh_catalog() -> None:
    path = _CATALOG_PATH
    if path is None or not path.exists():
        return
    mtime_ns = path.stat().st_mtime_ns
    if mtime_ns != _CATALOG_MTIME_NS:
        _load(path)


class Handler(BaseHTTPRequestHandler):
    """Minimal JSON API handler."""

    server_version = "DataHarborMock/1.0"

    def _send(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        _refresh_catalog()
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(HTTPStatus.OK, {"status": "ok", "rows": len(_CATALOG)})
            return
        if parsed.path != "/product_catalog":
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return

        token = self.headers.get("Authorization", "")
        if token and token != f"Bearer {_TOKEN}":
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return

        query = parse_qs(parsed.query)
        page = int(query.get("page", ["1"])[0])
        page_size = min(int(query.get("page_size", ["100"])[0]), 500)
        since = query.get("since", [None])[0]

        rows = _CATALOG
        if since:
            rows = [row for row in rows if str(row["valid_from"]) >= since]
        rows = sorted(rows, key=lambda row: (str(row["product_id"]), str(row["valid_from"])))

        start = (page - 1) * page_size
        end = start + page_size
        page_rows = rows[start:end]
        next_page = page + 1 if end < len(rows) else None
        self._send(
            HTTPStatus.OK,
            {"data": page_rows, "next_page": next_page, "total": len(rows), "page": page},
        )

    def log_message(self, fmt: str, *args: object) -> None:
        print(json.dumps({"service": "mockapi", "msg": fmt % args}), flush=True)


def main() -> int:
    """Run the mock API server."""
    parser = argparse.ArgumentParser(description="Serve the synthetic product catalog.")
    parser.add_argument("--data", type=Path, default=Path("data/api/product_catalog.json"))
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    global _CATALOG_PATH
    _CATALOG_PATH = args.data
    if args.data.exists():
        _load(args.data)
    else:
        print(json.dumps({"service": "mockapi", "warning": f"missing catalog {args.data}"}))
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(json.dumps({"service": "mockapi", "listening": f"{args.host}:{args.port}"}), flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
