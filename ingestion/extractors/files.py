"""CSV/XLSX drop-folder extractor with encoding and format handling."""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from ingestion.contracts.schema import SourceContract
from ingestion.extractors.common import normalize_row
from ingestion.models import Batch, RejectedRow, deterministic_batch_id
from ingestion.normalize import normalize_column

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")


def detect_encoding(path: Path) -> str:
    """Detect the most likely text encoding from a file sample."""
    sample = path.read_bytes()[:65536]
    for encoding in _ENCODINGS:
        try:
            sample.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FileDropExtractor:
    """Read every known file in a drop folder.

    Files are matched to contracts by filename prefix: ``orders_2024-01.csv``
    matches the ``orders`` entity. CSV and XLSX are supported.
    """

    def __init__(
        self,
        directory: Path,
        contracts: dict[str, SourceContract],
        source: str = "files",
    ) -> None:
        self.directory = Path(directory)
        self.source = source
        self._contracts = {
            contract.entity: contract
            for contract in contracts.values()
            if contract.source.startswith(f"{source}.")
        }

    def entities(self) -> list[str]:
        """Return the configured entities."""
        return sorted(self._contracts)

    def _contract_for(self, path: Path) -> SourceContract | None:
        stem = path.stem.lower().replace("-", "_")
        best: SourceContract | None = None
        for entity, contract in self._contracts.items():
            matches = stem == entity or stem.startswith(f"{entity}_")
            if matches and (best is None or len(entity) > len(best.entity)):
                best = contract
        return best

    def _read_csv(self, path: Path, encoding: str) -> Iterator[dict[str, Any]]:
        with path.open(encoding=encoding, newline="") as handle:
            reader = csv.reader(handle)
            try:
                header = next(reader)
            except StopIteration:
                return
            names = [normalize_column(name) for name in header]
            for values in reader:
                if not values or all(value == "" for value in values):
                    continue
                row: dict[str, Any] = {}
                for index, name in enumerate(names):
                    if not name:
                        continue
                    row[name] = values[index] if index < len(values) else None
                yield row

    def _read_xlsx(self, path: Path) -> Iterator[dict[str, Any]]:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = workbook.active
            rows = sheet.iter_rows(values_only=True)
            try:
                header = next(rows)
            except StopIteration:
                return
            names = [normalize_column(name) if name is not None else "" for name in header]
            for values in rows:
                if not values or all(value is None for value in values):
                    continue
                row: dict[str, Any] = {}
                for index, name in enumerate(names):
                    if not name:
                        continue
                    row[name] = values[index] if index < len(values) else None
                yield row
        finally:
            workbook.close()

    def _files(self) -> list[Path]:
        if not self.directory.exists():
            return []
        files: list[Path] = []
        for path in sorted(self.directory.iterdir()):
            is_supported = path.is_file() and path.suffix.lower() in {".csv", ".xlsx", ".xlsm"}
            if is_supported and self._contract_for(path) is not None:
                files.append(path)
        return files

    def extract(self, since: datetime | None = None) -> Iterable[Batch]:
        """Yield one batch per matching file."""
        for path in self._files():
            contract = self._contract_for(path)
            if contract is None:
                continue
            suffix = path.suffix.lower()
            encoding = "binary" if suffix in {".xlsx", ".xlsm"} else detect_encoding(path)
            iterator = (
                self._read_xlsx(path)
                if suffix in {".xlsx", ".xlsm"}
                else self._read_csv(path, encoding)
            )

            rows: list[dict[str, Any]] = []
            rejected: list[RejectedRow] = []
            date_formats: dict[str, int] = {"iso": 0, "slash": 0, "other": 0}
            decimal_comma = 0
            date_columns = {c.name for c in contract.columns if c.type == "date"}
            decimal_columns = {
                c.name for c in contract.columns if c.type in {"decimal", "numeric", "float", "number"}
            }

            for raw in iterator:
                for column in date_columns:
                    value = raw.get(column)
                    if value in (None, ""):
                        continue
                    text = str(value)
                    if "/" in text:
                        date_formats["slash"] += 1
                    elif "-" in text:
                        date_formats["iso"] += 1
                    else:
                        date_formats["other"] += 1
                for column in decimal_columns:
                    value = raw.get(column)
                    if isinstance(value, str) and "," in value:
                        decimal_comma += 1

                row, error = normalize_row(raw, contract)
                if error is not None:
                    rejected.append(error)
                elif row is not None:
                    rows.append(row)

            batch_id = deterministic_batch_id(
                contract.source, [path.name, _file_hash(path)]
            )
            yield Batch(
                source=contract.source,
                entity=contract.entity,
                batch_id=batch_id,
                rows=rows,
                rejected=rejected,
                metadata={
                    "file": path.name,
                    "encoding": encoding,
                    "date_formats": date_formats,
                    "decimal_comma_values": decimal_comma,
                    "rows_read": len(rows) + len(rejected),
                },
            )
