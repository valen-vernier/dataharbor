"""Tests for the CSV/XLSX drop-folder extractor."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from ingestion.contracts.loader import load_contracts
from ingestion.extractors.files import FileDropExtractor, detect_encoding
from ingestion.models import row_hash

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


def _write_customers(path: Path) -> None:
    path.write_text(
        "Customer ID,CUIT,Name,Email,Segment,City,Province,Updated At\n"
        "CUST00001,20-12345678-6,Ana Pérez,ana@example.com,VIP,Córdoba,Córdoba,2024-01-01\n"
        "CUST00002,20111111112,Beto Gómez,beto@example.com,Retail,Rosario,Santa Fe,31/01/2024\n"
        "CUST00003,20999999999,Bad Date,bad@example.com,Retail,Salta,Salta,not-a-date\n",
        encoding="utf-8-sig",
    )


def _write_orders(path: Path) -> None:
    path.write_text(
        "order_id,line_number,order_date,customer_id,product_id,store_id,"
        "quantity,unit_price,discount_pct,currency,channel\n"
        "O1,1,2024-01-15,CUST00001,PROD0001,ST001,2,\"1.234,50\",10,ARS,store\n"
        "O1,2,15/01/2024,CUST00001,PROD0002,ST001,1,100.5,0,ARS,store\n",
        encoding="utf-8",
    )


def test_detect_encoding_handles_bom(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    path.write_text("hola", encoding="utf-8-sig")
    assert detect_encoding(path) == "utf-8-sig"


def test_file_extractor_normalizes_rows(tmp_path: Path) -> None:
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    _write_customers(incoming / "customers.csv")
    _write_orders(incoming / "orders_2024-01.csv")

    contracts = load_contracts(CONTRACTS_DIR)
    extractor = FileDropExtractor(incoming, contracts)
    batches = list(extractor.extract())

    by_entity = {batch.entity: batch for batch in batches}
    customers = by_entity["customers"]
    orders = by_entity["orders"]

    assert len(customers.rows) == 2
    assert len(customers.rejected) == 1
    assert customers.rejected[0].reason == "INVALID_TYPE"
    assert customers.rows[0]["customer_id"] == "CUST00001"
    assert customers.rows[0]["cuit"] == "20123456786"
    assert customers.rows[1]["updated_at"] == "2024-01-31"
    assert customers.metadata["encoding"] == "utf-8-sig"

    assert len(orders.rows) == 2
    assert orders.rows[0]["unit_price"] == "1234.5"
    assert orders.metadata["decimal_comma_values"] == 1
    assert orders.metadata["date_formats"]["slash"] == 1


def test_file_extractor_is_deterministic(tmp_path: Path) -> None:
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    _write_orders(incoming / "orders_2024-01.csv")
    contracts = load_contracts(CONTRACTS_DIR)

    first = next(iter(FileDropExtractor(incoming, contracts).extract()))
    second = next(iter(FileDropExtractor(incoming, contracts).extract()))
    assert first.batch_id == second.batch_id
    first_hashes = [row_hash(row, first.columns) for row in first.rows]
    second_hashes = [row_hash(row, second.columns) for row in second.rows]
    assert first_hashes == second_hashes


def test_resend_file_has_same_row_hashes(tmp_path: Path) -> None:
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    _write_orders(incoming / "orders_2024-01.csv")
    (incoming / "orders_2024-01_resend.csv").write_bytes(
        (incoming / "orders_2024-01.csv").read_bytes()
    )
    contracts = load_contracts(CONTRACTS_DIR)
    batches = list(FileDropExtractor(incoming, contracts).extract())
    assert len(batches) == 2
    assert batches[0].batch_id != batches[1].batch_id
    hashes_first = {row_hash(row, batches[0].columns) for row in batches[0].rows}
    hashes_second = {row_hash(row, batches[1].columns) for row in batches[1].rows}
    assert hashes_first == hashes_second


def test_file_extractor_reads_xlsx(tmp_path: Path) -> None:
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(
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
    sheet.append(["PAY1", "O1", "31/01/2024", "cash", "1.234,50", "ARS", "approved"])
    workbook.save(incoming / "payments.xlsx")

    contracts = load_contracts(CONTRACTS_DIR)
    batch = next(iter(FileDropExtractor(incoming, contracts).extract()))
    assert batch.entity == "payments"
    assert batch.rows[0]["payment_date"] == "2024-01-31"
    assert batch.rows[0]["amount"] == "1234.5"
