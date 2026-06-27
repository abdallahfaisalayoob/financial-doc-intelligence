from decimal import Decimal
from pathlib import Path

from app.schemas.canonical import ReviewStatus
from app.services.ingestion.pipeline import process_document

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"


def test_bank_statement_extracted_and_balanced():
    doc = process_document(
        (SAMPLES / "bank_statement.txt").read_bytes(), "text/plain", org_id="o"
    )
    assert str(doc.doc_type) == "bank_statement"
    assert doc.statement_meta.opening_balance == Decimal("1000.00")
    assert doc.statement_meta.closing_balance == Decimal("1130.00")
    assert len(doc.transactions) == 3
    balance = next(c for c in doc.validation.checks if c.name == "statement_balance")
    assert balance.status == "pass"
    assert str(doc.review_status) == ReviewStatus.auto_confirmed.value


def test_unbalanced_statement_routes_to_review():
    bad = (SAMPLES / "bank_statement.txt").read_bytes().replace(
        b"Closing Balance: 1130.00", b"Closing Balance: 9999.00"
    )
    doc = process_document(bad, "text/plain", org_id="o")
    balance = next(c for c in doc.validation.checks if c.name == "statement_balance")
    assert balance.status == "fail"
    assert str(doc.review_status) == ReviewStatus.needs_review.value
